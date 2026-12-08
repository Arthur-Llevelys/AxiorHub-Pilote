#!/usr/bin/env python3
"""Suite de tests répartie sur plusieurs processus (5.6.103).

Même découverte que « python -m unittest discover -s tests -t tests », mais chaque module
(ou chaque classe d'un module long) tourne dans son propre processus Python, plusieurs à la fois.

  python scripts/tests-paralleles.py                 # toute la suite, un processus par cœur moins un
  python scripts/tests-paralleles.py -j 8            # huit processus
  python scripts/tests-paralleles.py test_v5662 test_v410
  python scripts/tests-paralleles.py --sortie resultats.json
  python scripts/tests-paralleles.py --cibles origin/main   # seulement les tests concernés par les changements (5.6.113)

Chaque processus a son propre dossier temporaire. Un module qui dépasse --delai est arrêté
et compté en erreur, au lieu de bloquer toute la suite. Les durées mesurées sont gardées dans
.durees-tests.json (non versionné) : les tâches longues partent en premier, et les modules
de plus de --decoupe secondes sont découpés par classe de tests au passage suivant.

5.6.113 (lot 0.2) : tests ciblés. Une suite complète enregistre au passage, avec sys.monitoring (Python 3.12 et
plus, événement PY_START coupé après le premier passage de chaque fonction), quelles fonctions du produit chaque
module de test exécute : c'est la carte .carte-tests.json (non versionnée, jamais livrée). « --cibles REF » lit
« git diff -U0 REF » (changements validés et non validés), en déduit les fonctions touchées puis les modules de test
qui les exécutent, y ajoute les tests qui citent un fichier modifié (fichiers statiques, scripts, documentation), les
tests modifiés eux-mêmes et un socle toujours lancé (SOCLE). Repli sur la suite complète si un module central change
(CENTRAUX) ou si la carte est absente, partielle ou périmée (enregistrée sur un commit qui n'est pas un ancêtre de HEAD).
La comparaison part de merge-base(commit de la carte, REF) : un changement fait entre la carte et REF compte aussi.
Ce que la carte ne voit pas (sys.monitoring ne relève que le processus des tests) :
- données lues à l'exécution (DONNEES : catalogues agent/locales/*.json, openwebui-versions.json, scripts/carbon5689/*.json…) :
  tests qui exécutent un fichier Python qui nomme le fichier ou un de ses dossiers (son lecteur), plus les tests qui le citent ;
- code lancé seulement en sous-processus (scripts lancés par un test ou par le produit) : absent de la carte ; tests qui le
  citent (un test qui lance un script nomme son chemin) et tests qui exécutent son lanceur ;
- dans les deux cas, sans aucun test ni lecteur trouvé : suite complète.

Le résumé final reprend la forme de unittest (« Ran N tests in S s », « OK » ou « FAILED (...) »),
et le code de sortie vaut 1 en cas d'échec ou d'erreur.
"""
import argparse
import ast
import concurrent.futures
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
TESTS = RACINE / 'tests'
DUREES = RACINE / '.durees-tests.json'
DUREES_REFERENCE = RACINE / 'scripts' / 'durees-tests-reference.json'   # 5.6.119 (lot 0.4) : versionnée, mise à jour en fin de version
CARTE = RACINE / '.carte-tests.json'          # 5.6.113 : carte « fonction du produit → modules de test » (non versionnée)
VERSION_CARTE = 1
# Changement d'un de ces fichiers : suite complète (chaque test en dépend, la carte ne départage rien).
CENTRAUX = ('agent/desk.py', 'agent/common.py', 'agent/web.py', 'agent/shell501.py', 'agent/ui_helpers.py')
CENTRAUX_DOSSIERS = ('agent/migrations/', 'agent/_vendor/')
# Toujours lancés avec des tests ciblés : liste de livraison, paquet CSS, garde de confidentialité, catalogues i18n, garde SQLite.
SOCLE = (
    'test_v56103_outillage',
    'test_v370.PublicPackage370', 'test_v5624.Release', 'test_v5634.Release',
    'test_v520.Interface.test_single_stylesheet_everywhere_and_bundle_up_to_date',
    'test_v5643.ProduireLisible.test_styles_sources_bundle_et_contrastes',
    'test_v560.PublicRepository',
    'test_v56107_langues.Cles',
    'test_v56109_secours.Garde', 'test_v56109_integration_i1.GardeStatique',
)
NOMS_GENERIQUES = {'__init__.py', 'README.md', 'index.html', 'index.js', 'main.py', 'style.css', 'app.js'}
# Données lues à l'exécution (hors carte) et emplacements qui n'en contiennent pas (documentation, licences, CI, tests).
DONNEES = ('.json', '.yaml', '.yml', '.toml', '.csv', '.ini', '.cfg', '.txt', '.eml', '.xml')
HORS_EXECUTION = ('docs/', 'LICENSES/', '.github/', 'tests/')
DOSSIERS_GENERIQUES = {'agent', 'scripts', 'static', 'tests'}


# --- côté processus de test ---------------------------------------------------------------

def _chemins():
    """Mêmes chemins d'import que « python -m unittest discover -s tests -t tests » lancé depuis la racine."""
    ici = str(Path(__file__).resolve().parent)
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or '.') != ici]
    sys.path.insert(0, str(RACINE))
    sys.path.insert(0, str(TESTS))

def _enregistreur():
    """5.6.113 : relève les fonctions du produit exécutées (une fois chacune : PY_START est coupé après le premier passage, le coût
    reste négligeable). Rend une fonction d'arrêt qui donne l'ensemble {(fichier relatif, nom qualifié)}, ou None sans sys.monitoring."""
    mon = getattr(sys, 'monitoring', None)
    if mon is None:
        return None
    outil = next((i for i in (mon.COVERAGE_ID, 3, 4) if mon.get_tool(i) is None), None)
    if outil is None:
        return None
    racine = os.path.normcase(str(RACINE)) + os.sep
    exclus = tuple(os.path.normcase(str(RACINE / x)) for x in ('tests', 'agent/_vendor', 'scripts/tests-paralleles.py'))
    vus = set()

    def debut(code, decalage):
        f = os.path.normcase(code.co_filename)
        if f.startswith(racine) and not f.startswith(exclus):
            vus.add((code.co_filename, code.co_qualname))
        return mon.DISABLE

    mon.use_tool_id(outil, 'axiorhub-carte-tests')
    mon.register_callback(outil, mon.events.PY_START, debut)
    mon.set_events(outil, mon.events.PY_START)

    def arreter():
        mon.set_events(outil, mon.events.NO_EVENTS)
        mon.register_callback(outil, mon.events.PY_START, None)
        mon.free_tool_id(outil)
        releve = set()
        for f, q in vus:
            try:
                releve.add((Path(f).resolve().relative_to(RACINE).as_posix(), q))
            except (OSError, ValueError):
                pass
        return releve
    return arreter


def _executer(nom, sortie, carte=False):
    """Exécute un module ou une classe (« test_vX » ou « test_vX.Classe ») et écrit un JSON (avec ``carte`` : fonctions exécutées)."""
    _chemins()
    arreter = _enregistreur() if carte else None
    tampon = io.StringIO()
    resultat = {'nom': nom, 'tests': 0, 'echecs': [], 'erreurs': [], 'ignores': 0,
                'echecs_attendus': 0, 'succes_inattendus': 0}
    debut = time.monotonic()
    ancien_out, ancien_err = sys.stdout, sys.stderr
    try:
        sys.stdout = sys.stderr = tampon
        suite = unittest.defaultTestLoader.loadTestsFromName(nom)
        r = unittest.TextTestRunner(stream=tampon, verbosity=1).run(suite)
        resultat['tests'] = r.testsRun
        resultat['echecs'] = [(t.id(), tb) for t, tb in r.failures]
        resultat['erreurs'] = [(t.id(), tb) for t, tb in r.errors]
        resultat['ignores'] = len(r.skipped)
        resultat['echecs_attendus'] = len(r.expectedFailures)
        resultat['succes_inattendus'] = len(r.unexpectedSuccesses)
    except unittest.SkipTest:                   # module entier sans objet ici (ex. installateur Linux sous Windows) : compté comme discover
        resultat['tests'] = 1
        resultat['ignores'] = 1
    except BaseException:                       # import impossible, sortie brutale…
        resultat['erreurs'].append((nom, traceback.format_exc()))
    finally:
        sys.stdout, sys.stderr = ancien_out, ancien_err
        if arreter is not None:
            resultat['fonctions'] = sorted(arreter())
    resultat['duree'] = round(time.monotonic() - debut, 2)
    resultat['journal'] = tampon.getvalue()[-20000:]
    Path(sortie).write_text(json.dumps(resultat, ensure_ascii=False), encoding='utf-8')


def _lister_classes(module, sortie):
    """Écrit la liste des classes de tests d'un module (pour découper les modules longs)."""
    _chemins()
    classes = []
    try:
        suite = unittest.defaultTestLoader.loadTestsFromName(module)
        def parcourir(s):
            for t in s:
                if isinstance(t, unittest.TestSuite):
                    parcourir(t)
                else:
                    c = '%s.%s' % (module, type(t).__name__)
                    if type(t).__module__ == module and c not in classes:
                        classes.append(c)
                    elif type(t).__module__ != module:
                        raise ValueError('test importé d’un autre module')
        parcourir(suite)
    except Exception:
        classes = []                             # on garde le module entier
    Path(sortie).write_text(json.dumps(classes), encoding='utf-8')


# --- côté chef d'orchestre ----------------------------------------------------------------

def _modules(motif):
    return sorted(p.stem for p in TESTS.glob(motif) if p.is_file())


def _charger_durees(reference=False):
    """Durées mesurées sur ce poste ; à défaut (machine de GitHub), copie de référence versionnée (5.6.119, lot 0.4).
    ``reference=True`` : la référence seule, pour que toutes les machines d'un découpage en tranches calculent la même liste."""
    for chemin in (() if reference else (DUREES,)) + (DUREES_REFERENCE,):
        try:
            return json.loads(chemin.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
    return {}


def repartir_tranches(taches, total, durees):
    """5.6.119 (lot 0.4) : ``total`` tranches équilibrées, déterministes (même entrée → même découpage sur toutes les machines).
    Chaque tâche est dans une tranche et une seule. Plus longue d'abord (durée de référence, sinon 30 s), vers la tranche la moins chargée ;
    égalités départagées par le nom puis par le rang de la tranche."""
    if total < 1:
        raise ValueError('nombre de tranches invalide')
    def estimation(t):
        if t in durees:
            return float(durees[t])
        m = t.split('.')[0]
        n = sum(1 for x in taches if x.split('.')[0] == m)
        return float(durees.get(m, 30.0)) / max(n, 1)
    tranches = [[] for _ in range(total)]
    charges = [0.0] * total
    for t in sorted(set(taches), key=lambda x: (-estimation(x), x)):
        i = min(range(total), key=lambda k: (charges[k], k))
        tranches[i].append(t)
        charges[i] += estimation(t)
    return tranches


def lire_tranche(texte):
    """« 2/3 » → (2, 3) ; refus clair sinon."""
    m = re.fullmatch(r'\s*(\d+)\s*/\s*(\d+)\s*', str(texte or ''))
    if not m or not 1 <= int(m.group(1)) <= int(m.group(2)):
        raise ValueError('tranche attendue sous la forme N/M (1 ≤ N ≤ M) : %s' % texte)
    return int(m.group(1)), int(m.group(2))


def nom_unittest(ident):
    """« test_v1.Classe.test_x » → « test_x (test_v1.Classe.test_x) », forme de unittest lue par recette.parse et ci-annotate (5.6.119)."""
    ident = str(ident)
    return '%s (%s)' % (ident.rsplit('.', 1)[-1], ident) if '.' in ident and ' ' not in ident else ident


def resume_github(resultats, tests, duree, titre='Tests'):
    """5.6.119 (lot 0.6) : résumé lisible dans la page de l'essai GitHub ($GITHUB_STEP_SUMMARY), une ligne par test en défaut."""
    chemin = os.environ.get('GITHUB_STEP_SUMMARY')
    if not chemin:
        return
    lignes = ['### %s : %d tests en %.0f min' % (titre, tests, duree / 60)]
    defauts = [(ident, tb) for r in resultats for ident, tb in list(r['erreurs']) + list(r['echecs'])]
    if not defauts:
        lignes.append('Aucun test en défaut.')
    for ident, tb in defauts[:200]:
        motif = [x.strip() for x in str(tb).strip().splitlines() if x.strip()][-1:] or ['']
        lignes.append('- `%s` : %s' % (ident, motif[0][:300].replace('|', '/')))
    try:
        with open(chemin, 'a', encoding='utf-8') as f:
            f.write('\n'.join(lignes) + '\n')
    except OSError:
        pass


# --- tests ciblés (5.6.113) ------------------------------------------------------------------

def _git(*args):
    r = subprocess.run(['git', '-c', 'core.quotepath=off'] + list(args), cwd=str(RACINE), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError('git %s : %s' % (' '.join(args[:2]), r.stderr.decode('utf-8', 'replace').strip()[:300]))
    return r.stdout.decode('utf-8', 'replace')


def fonctions_du_source(source):
    """Intervalles (début, fin, nom qualifié) des fonctions d'un source Python, noms au format de ``code.co_qualname``."""
    intervalles = []

    def visiter(noeud, prefixe):
        for enfant in ast.iter_child_nodes(noeud):
            if isinstance(enfant, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nom = prefixe + enfant.name
                intervalles.append((enfant.lineno, enfant.end_lineno or enfant.lineno, nom))
                visiter(enfant, nom + '.<locals>.')
            elif isinstance(enfant, ast.ClassDef):
                visiter(enfant, prefixe + enfant.name + '.')
            else:
                visiter(enfant, prefixe)
    visiter(ast.parse(source), '')
    return intervalles


def nom_de_ligne(intervalles, ligne):
    """Fonction la plus intérieure qui contient la ligne ; « <module> » hors de toute fonction (corps de module ou de classe)."""
    dedans = [(fin - debut, nom) for debut, fin, nom in intervalles if debut <= ligne <= fin]
    return min(dedans)[1] if dedans else '<module>'


def _noms_touches(source, lignes):
    if source is None or not lignes:
        return set()
    intervalles = fonctions_du_source(source)
    return {nom_de_ligne(intervalles, n) for n in lignes}


def changements(ref):
    """Fichiers modifiés depuis ``ref`` (validés, non validés, nouveaux non suivis) et, pour les sources Python, les fonctions touchées :
    {chemin: ensemble de noms qualifiés, ou None si le fichier entier est concerné (nouveau, supprimé, illisible…)}."""
    diff = _git('diff', '-U0', '--no-renames', '--no-ext-diff', '--no-color', '--src-prefix=a/', '--dst-prefix=b/', ref, '--')

    def chemin_de(texte):
        texte = texte.rstrip('	')
        if texte == '/dev/null':
            return None
        if texte.startswith('"') and texte.endswith('"'):     # nom cité par git (caractères spéciaux)
            texte = texte[1:-1].encode('latin-1', 'backslashreplace').decode('unicode_escape').encode('latin-1').decode('utf-8', 'replace')
        return texte[2:]
    fichiers, courant = {}, None
    for ligne in diff.splitlines():
        if ligne.startswith('diff --git '):
            courant = {'ancien': None, 'nouveau': None, 'anciennes': [], 'nouvelles': [], 'points': []}
        elif courant is not None and ligne.startswith('--- '):
            courant['ancien'] = chemin_de(ligne[4:])
        elif courant is not None and ligne.startswith('+++ '):
            courant['nouveau'] = chemin_de(ligne[4:])
            fichiers[courant['nouveau'] or courant['ancien']] = courant
        elif courant is not None and ligne.startswith('@@'):
            m = re.match(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@', ligne)
            if m:
                a, b, c, d = int(m.group(1)), int(m.group(2) or 1), int(m.group(3)), int(m.group(4) or 1)
                courant['anciennes'] += range(a, a + b)
                courant['nouvelles'] += range(c, c + d)
                if not d:
                    courant['points'] += [c, c + 1]     # suppression pure : les lignes qui l'encadrent dans la version actuelle
    for nouveau in _git('ls-files', '--others', '--exclude-standard').splitlines():
        if nouveau.strip():
            fichiers.setdefault(nouveau.strip(), {'ancien': None, 'nouveau': nouveau.strip(), 'anciennes': [], 'nouvelles': [], 'points': []})
    resultat = {}
    for chemin, f in fichiers.items():
        if not chemin.endswith('.py') or f['nouveau'] is None or f['ancien'] is None:
            resultat[chemin] = None
            continue
        try:
            actuel = (RACINE / f['nouveau']).read_text(encoding='utf-8')
            ancien = _git('show', '%s:%s' % (ref, f['ancien'])) if f['anciennes'] else None
            resultat[chemin] = _noms_touches(actuel, f['nouvelles'] + f['points']) | _noms_touches(ancien, f['anciennes'])
        except (OSError, SyntaxError, ValueError, RuntimeError):
            resultat[chemin] = None
    return resultat


def lire_carte(chemin=None):
    try:
        carte = json.loads(Path(chemin or CARTE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return carte if isinstance(carte, dict) and carte.get('version') == VERSION_CARTE else None


def fusionner_carte(ancienne, releves, complete, commit):
    """Carte mise à jour : ``releves`` = {module de test: [(fichier, nom qualifié), …]}. Une suite complète repart de zéro ; une suite
    partielle remplace seulement les modules relevés et garde le commit (et l'état « partielle ») de l'ancienne carte."""
    base = ancienne if (ancienne and not complete) else {'modules': [], 'fonctions': {}, 'commit': commit, 'complete': complete}
    modules = list(base['modules'])
    index = {m: i for i, m in enumerate(modules)}
    masques = {f: {q: int(h, 16) for q, h in noms.items()} for f, noms in base['fonctions'].items()}
    efface = 0
    for m in releves:
        if m not in index:
            index[m] = len(modules)
            modules.append(m)
        efface |= 1 << index[m]
    for noms in masques.values():
        for q in noms:
            noms[q] &= ~efface
    for m, fonctions in releves.items():
        bit = 1 << index[m]
        for f, q in fonctions:
            noms = masques.setdefault(f, {})
            noms[q] = noms.get(q, 0) | bit
    return {'version': VERSION_CARTE, 'commit': base.get('commit') or commit, 'complete': bool(base.get('complete')),
            'cree': time.strftime('%Y-%m-%dT%H:%M:%S'), 'modules': modules,
            'fonctions': {f: {q: format(v, 'x') for q, v in sorted(noms.items()) if v} for f, noms in sorted(masques.items())
                          if any(noms.values())}}


def _citants(chemin, sources, dans_carte):
    """Modules de test dont le source cite le fichier (chemin relatif, nom du fichier, ou nom du module Python hors carte)."""
    nom = Path(chemin).name
    motifs = [re.escape(chemin)]
    if nom not in NOMS_GENERIQUES:
        motifs.append(r'(?<![\w.-])' + re.escape(nom) + r'(?![\w-])')
        if chemin.endswith('.py') and not dans_carte and len(Path(chemin).stem) >= 5:
            motifs.append(r'\b' + re.escape(Path(chemin).stem) + r'\b')
    expression = re.compile('|'.join(motifs))
    return {m for m, texte in sources.items() if expression.search(texte)}


def _lecteurs(chemin, produits):
    """Sources Python du produit qui nomment le fichier (nom) ou un de ses dossiers (composant de chemin entre guillemets ou barres) :
    son lecteur (données) ou son lanceur (script en sous-processus)."""
    p = Path(chemin)
    motifs = [] if p.name in NOMS_GENERIQUES else [r'(?<![\w.-])' + re.escape(p.name) + r'(?![\w-])']
    motifs += [r'''['"/\\]''' + re.escape(d) + r'''['"/\\]''' for d in p.parent.parts
               if d not in DOSSIERS_GENERIQUES and len(d) >= 4]   # « en », « de » : trop courants pour désigner un dossier
    if not motifs:
        return set()
    expression = re.compile('|'.join(motifs))
    return {f for f, texte in produits.items() if f != chemin and expression.search(texte)}


def selectionner(carte, modifies, sources, socle=SOCLE, produits=None):
    """Tâches à lancer pour les changements ``modifies`` ({chemin: noms touchés | None}), ou (None, motif) pour la suite complète.
    ``sources`` = {module de test: texte du source} ; ``produits`` = {chemin: texte} des sources Python du produit (lecteurs, lanceurs)."""
    if not carte:
        return None, 'carte des tests absente ou illisible (elle est enregistrée par une suite complète)'
    if not carte.get('complete'):
        return None, 'carte des tests partielle'
    centraux = sorted(c for c in modifies if c in CENTRAUX or c.startswith(CENTRAUX_DOSSIERS))
    if centraux:
        return None, 'module central modifié : ' + ', '.join(centraux[:3])
    modules = carte['modules']

    def de_masque(h):
        v = int(h, 16)
        return {modules[i] for i in range(len(modules)) if v >> i & 1}
    choisis = set()
    for chemin, noms in modifies.items():
        p = Path(chemin)
        if chemin.startswith('tests/') and p.name.startswith('test_') and p.suffix == '.py':
            if p.stem in sources:
                choisis.add(p.stem)
            continue
        fonctions = carte['fonctions'].get(chemin)
        citants = _citants(chemin, sources, fonctions is not None)
        choisis |= citants
        if fonctions is None:
            if (p.suffix == '.py' or p.suffix.lower() in DONNEES) and not chemin.startswith(HORS_EXECUTION):
                # donnée lue à l'exécution, ou code jamais exécuté dans le processus des tests (sous-processus) : la carte ne dit rien
                par_lecteurs = set()
                for lecteur in _lecteurs(chemin, produits or {}):
                    if lecteur in carte['fonctions']:
                        for h in carte['fonctions'][lecteur].values():
                            par_lecteurs |= de_masque(h)
                    else:                                  # lecteur lui-même lancé en sous-processus : tests qui le citent
                        par_lecteurs |= _citants(lecteur, sources, False)
                choisis |= par_lecteurs
                if not citants and not par_lecteurs:
                    return None, 'fichier hors de la carte (donnée ou sous-processus) sans test ni lecteur connu : ' + chemin
            continue
        for nom in (set(fonctions) if noms is None else noms):
            if nom in fonctions:
                choisis |= de_masque(fonctions[nom])
            else:                                   # fonction nouvelle ou jamais exécutée par la carte : tous les tests du fichier
                for h in fonctions.values():
                    choisis |= de_masque(h)
    choisis = {m for m in choisis if m in sources}
    taches = sorted(choisis) + [s for s in socle if s.split('.')[0] not in choisis and s.split('.')[0] in sources]
    return taches, '%d module(s) concerné(s) par %d fichier(s) modifié(s), plus le socle' % (len(choisis), len(modifies))


def cibler(ref, carte_partielle=False):
    """Tâches ciblées depuis ``ref`` ; (None, motif) pour la suite complète."""
    carte = lire_carte()
    if carte and carte_partielle:
        carte = dict(carte, complete=True)
    if carte:
        try:
            _git('merge-base', '--is-ancestor', carte['commit'], 'HEAD')
        except RuntimeError:
            return None, 'carte des tests périmée (enregistrée sur %s, qui n’est pas un ancêtre de HEAD)' % str(carte.get('commit'))[:12]
    base = base_de_comparaison(carte, ref)
    modifies = changements(base)
    sources = {p.stem: p.read_text(encoding='utf-8', errors='replace') for p in TESTS.glob('test_*.py') if p.is_file()}
    produits = {}
    for chemin in _git('ls-files', '-co', '--exclude-standard', '--', '*.py').splitlines():
        chemin = chemin.strip()
        if chemin and not chemin.startswith(('tests/', 'agent/_vendor/')) and chemin != 'scripts/tests-paralleles.py' and (RACINE / chemin).is_file():
            produits[chemin] = (RACINE / chemin).read_text(encoding='utf-8', errors='replace')
    return selectionner(carte, modifies, sources, produits=produits)


def base_de_comparaison(carte, ref):
    """merge-base(commit de la carte, ``ref``) : la carte ne connaît que l'état de son commit ; ce qui a changé entre lui et ``ref``
    (``ref`` plus récent que la carte) doit compter aussi. Sans carte : ``ref``."""
    if not carte or not carte.get('commit'):
        return ref
    try:
        return _git('merge-base', str(carte['commit']), ref).strip() or ref
    except RuntimeError:
        return ref


def _arreter(proc):
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        proc.kill()


def _lancer(args_internes, dossier, delai):
    """Lance ce script en mode interne dans un processus dédié ; renvoie (code, sortie texte)."""
    env = dict(os.environ)
    for v in ('TMP', 'TEMP', 'TMPDIR'):
        env[v] = str(dossier)
    env.setdefault('PYTHONUTF8', '1')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve())] + args_internes,
                            cwd=str(RACINE), env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        sortie, _ = proc.communicate(timeout=delai)
        return proc.returncode, sortie.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        _arreter(proc)
        try:
            sortie, _ = proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            sortie = b''
        return None, sortie.decode('utf-8', 'replace')


def _taches(modules, durees, decoupe, base, delai):
    """Remplace les modules longs par leurs classes, puis trie du plus long au plus court."""
    taches = []
    for m in modules:
        if durees.get(m, 0) > decoupe:
            d = Path(tempfile.mkdtemp(prefix='liste-', dir=base))
            f = d / 'classes.json'
            _lancer(['--interne-lister', m, str(f)], d, delai)
            try:
                classes = json.loads(f.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                classes = []
            if len(classes) > 1:
                taches.extend(classes)
                continue
        taches.append(m)
    def estimation(t):
        if t in durees:
            return durees[t]
        m = t.split('.')[0]
        n = sum(1 for x in taches if x.split('.')[0] == m)
        return durees.get(m, 30.0) / max(n, 1)
    return sorted(taches, key=estimation, reverse=True)


def main(argv=None):
    p = argparse.ArgumentParser(description='Suite de tests répartie sur plusieurs processus.')
    p.add_argument('modules', nargs='*', help='modules ou classes (défaut : tous les tests/test_*.py)')
    p.add_argument('-j', '--processus', type=int, default=max(1, min((os.cpu_count() or 2) - 1, 12)),
                   help='processus simultanés (défaut : cœurs moins un, 12 au plus)')
    p.add_argument('--motif', default='test_*.py', help='motif de découverte (défaut : test_*.py)')
    p.add_argument('--delai', type=int, default=1800, help='secondes au plus par tâche (défaut : 1800)')
    p.add_argument('--decoupe', type=float, default=120.0,
                   help='au-delà de cette durée mesurée (s), un module est découpé par classe')
    p.add_argument('--sortie', help='écrit le détail des résultats dans ce fichier JSON')
    p.add_argument('-v', '--verbeux', action='store_true', help='une ligne par tâche terminée')
    p.add_argument('--cibles', metavar='REF', help='seulement les tests concernés par « git diff REF » (carte .carte-tests.json)')
    p.add_argument('--carte', action='store_true',
                   help='enregistrer la carte des tests même sur une partie de la suite (toujours fait par une suite complète)')
    p.add_argument('--carte-partielle', action='store_true', help='avec --cibles : accepter une carte partielle (essai du mécanisme)')
    p.add_argument('--tranche', metavar='N/M', help='5.6.119 : seulement la tranche N sur M de la suite (découpage déterministe)')
    p.add_argument('--interne-executer', nargs=2, help=argparse.SUPPRESS)
    p.add_argument('--interne-carte', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--interne-lister', nargs=2, help=argparse.SUPPRESS)
    a = p.parse_args(argv)

    if a.interne_executer:
        _executer(*a.interne_executer, carte=a.interne_carte)
        return 0
    if a.interne_lister:
        _lister_classes(*a.interne_lister)
        return 0

    debut = time.monotonic()
    durees = _charger_durees()
    base = Path(tempfile.mkdtemp(prefix='axh-tests-'))
    if a.cibles and a.modules:
        p.error('--cibles choisit lui-même les modules')
    modules = a.modules or _modules(a.motif)
    complete = not a.modules and a.motif == 'test_*.py'
    choix = None
    if a.cibles:
        try:
            choix, motif = cibler(a.cibles, a.carte_partielle)
        except RuntimeError as exc:
            print('Tests ciblés impossibles : %s' % exc, file=sys.stderr)
            return 2
        print(('Tests ciblés : %s.' if choix is not None else 'Suite complète : %s.') % motif, flush=True)
    if choix is not None:
        taches, complete = choix, False
    else:
        taches = _taches(modules, durees, a.decoupe, base, a.delai) if not a.modules else list(modules)
    if a.tranche:
        try:
            rang, nombre = lire_tranche(a.tranche)
        except ValueError as exc:
            p.error(str(exc))
        if choix is None and not a.modules:     # liste identique sur toutes les machines : découpage par classes d'après la référence
            reference = _charger_durees(reference=True)
            taches = _taches(modules, reference, a.decoupe, base, a.delai)
        else:
            reference = durees
        taches = sorted(repartir_tranches(taches, nombre, reference)[rang - 1])
        complete = False
        print('Tranche %d sur %d.' % (rang, nombre), flush=True)
    enregistrer = (complete or a.carte) and hasattr(sys, 'monitoring')
    total = len(taches)
    print('%d tâche(s) sur %d processus.' % (total, a.processus), flush=True)

    verrou = threading.Lock()
    resultats = []

    def une(nom):
        d = Path(tempfile.mkdtemp(prefix='t-', dir=base))
        f = d / 'resultat.json'
        code, sortie = _lancer(['--interne-executer', nom, str(f)] + (['--interne-carte'] if enregistrer else []), d, a.delai)
        try:
            r = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            motif = 'délai de %d s dépassé' % a.delai if code is None else 'processus terminé (code %s) sans résultat' % code
            r = {'nom': nom, 'tests': 0, 'echecs': [], 'ignores': 0, 'echecs_attendus': 0,
                 'succes_inattendus': 0, 'duree': a.delai if code is None else 0,
                 'erreurs': [(nom, motif + '\n' + sortie[-5000:])], 'journal': sortie[-20000:]}
        shutil.rmtree(d, ignore_errors=True)
        with verrou:
            resultats.append(r)
            ok = not r['echecs'] and not r['erreurs']
            if a.verbeux or not ok:
                print('[%3d/%d] %-60s %4d tests %7.1f s %s' % (
                    len(resultats), total, nom, r['tests'], r['duree'],
                    'OK' if ok else 'ÉCHEC'), flush=True)
            elif len(resultats) % 25 == 0:
                print('[%3d/%d] …' % (len(resultats), total), flush=True)
        return r

    with concurrent.futures.ThreadPoolExecutor(max_workers=a.processus) as pool:
        list(pool.map(une, taches))
    shutil.rmtree(base, ignore_errors=True)

    # durées : par tâche, et cumul par module pour décider du découpage au passage suivant
    par_module = {}
    for r in resultats:
        durees[r['nom']] = r['duree']
        m = r['nom'].split('.')[0]
        par_module[m] = par_module.get(m, 0) + r['duree']
    for m, d in par_module.items():
        durees[m] = round(d, 2)
    try:
        DUREES.write_text(json.dumps(durees, indent=1, sort_keys=True), encoding='utf-8')
    except OSError:
        pass
    if enregistrer:                              # 5.6.113 : carte des tests (fonctions exécutées par module de test)
        releves = {}
        for r in resultats:
            releves.setdefault(r['nom'].split('.')[0], set()).update(tuple(x) for x in r.get('fonctions', ()))
        try:
            commit = _git('rev-parse', 'HEAD').strip()
            CARTE.write_text(json.dumps(fusionner_carte(lire_carte(), releves, complete, commit), separators=(',', ':')), encoding='utf-8')
        except (OSError, RuntimeError) as exc:
            print('Carte des tests non enregistrée : %s' % exc, file=sys.stderr)

    tests = sum(r['tests'] for r in resultats)
    echecs = [e for r in resultats for e in r['echecs']]
    erreurs = [e for r in resultats for e in r['erreurs']]
    ignores = sum(r['ignores'] for r in resultats)
    for titre, liste in (('ERROR', erreurs), ('FAIL', echecs)):
        for ident, tb in liste:
            print('=' * 70)
            print('%s: %s' % (titre, nom_unittest(ident)))
            print('-' * 70)
            print(tb)
    duree = time.monotonic() - debut
    print('-' * 70)
    print('Ran %d tests in %.3fs' % (tests, duree))
    print()
    details = []
    if echecs:
        details.append('failures=%d' % len(echecs))
    if erreurs:
        details.append('errors=%d' % len(erreurs))
    if ignores:
        details.append('skipped=%d' % ignores)
    if echecs or erreurs:
        print('FAILED (%s)' % ', '.join(details))
    else:
        print('OK' + (' (%s)' % ', '.join(details) if details else ''))
    lents = sorted(resultats, key=lambda r: r['duree'], reverse=True)[:5]
    print('Tâches les plus longues : ' + ', '.join('%s %.0f s' % (r['nom'], r['duree']) for r in lents))
    resume_github(resultats, tests, duree, 'Tests' + (' (tranche %s)' % a.tranche if a.tranche else ''))
    if a.sortie:
        Path(a.sortie).write_text(json.dumps({'tests': tests, 'duree': round(duree, 1),
                                              'echecs': len(echecs), 'erreurs': len(erreurs),
                                              'ignores': ignores, 'taches': resultats},
                                             ensure_ascii=False, indent=1), encoding='utf-8')
    return 1 if (echecs or erreurs) else 0


if __name__ == '__main__':
    sys.exit(main())

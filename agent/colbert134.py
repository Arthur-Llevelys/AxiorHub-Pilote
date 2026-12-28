"""5.6.134 (ALRE-6) : ColBERT, comparer la question à chaque mot des pièces.

La recherche par le sens résume un passage entier en une seule empreinte : une phrase décisive s'y noie. ColBERT garde une empreinte par mot. AxiorHub compare ainsi la
question à toutes les pièces du dossier et propose à l'IA locale les dix passages les plus proches, avec ceux qu'elle a déjà. Elle choisit ; rien n'est retiré.

- Modèle mLateOn (LightOn, licence Apache 2.0), 347 Mo, téléchargé une fois sur le clic d'un administrateur, à une version figée et vérifiée. Il tourne sur le processeur de
  ce poste ; aucune pièce ni aucune question ne sort du cabinet.
- Les empreintes d'un dossier se préparent au premier travail complet, puis se complètent quand une pièce change. Elles sont rangées à part (``colbert134/empreintes.sqlite3``),
  sans aucun texte, et se refont toujours depuis l'index. Une pièce retirée de l'index y perd les siennes ; les dossiers les moins récents sont vidés au-delà de deux gigaoctets.
- Modèle absent, moteur absent (Mac Intel) ou panne : la recherche habituelle est rendue telle quelle.
Mesures : docs/MESURE-RECHERCHE-5.6.134.md."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import threading
import time

from .common import Stop

DOSSIER = 'colbert134'
REVISION = 'bbd883ae1fadb563056ff73b1061ae8172a3fcda'
URL = 'https://huggingface.co/lightonai/mLateOn/resolve/%s/%s'
FICHIERS = {'model_int8.onnx': (312794488, '470c17cd1a6bc2fe2553126f23694ba4b9f76c8c811b863c6fbfa65445a70ac3'),
            'tokenizer.json': (34363805, '33b6ce1724e107a3298219a322b4c963fcfcb9c8661bd1f30189bdd0d36c4669')}
OCTETS = sum(n for n, _ in FICHIERS.values())
MOTS = 'mots.npz'          # découpage en mots, préparé une fois depuis tokenizer.json ; sa présence dit que l'installation est finie
DEBUT, FIN, MASQUE, QUESTION, PASSAGE = 2, 1, 4, 256000, 256001      # repères du modèle
DIMENSIONS = 128
TRANCHE, PAS = 1100, 800   # caractères comparés à la fois dans un passage de l'index
VUE, PAS_VUE = 420, 260    # la partie de la tranche montrée ensuite à l'IA
COURT = 250                # en dessous de cet écart, deux tranches de fin de passage font double emploi
PROCHES = 10               # passages proposés à l'IA
LOT = 16
TRANCHES = 6000            # tranches comparées au plus par question ; au-delà, les pièces déjà trouvées d'abord
SECONDES = 180.0           # préparation au plus par travail : le reste se fait au travail suivant
PLAFOND = 2 * 1024 ** 3
OISIF = 300.0              # secondes avant de rendre la mémoire du modèle
VERSION = 1
SCHEMA = '''
CREATE TABLE IF NOT EXISTS mots134(matter TEXT NOT NULL,source_id TEXT NOT NULL,chunk_no INTEGER NOT NULL,debut INTEGER NOT NULL,fin INTEGER NOT NULL,version INTEGER NOT NULL,
  empreinte TEXT NOT NULL,vecteurs BLOB NOT NULL,PRIMARY KEY(matter,source_id,chunk_no,debut));
CREATE TABLE IF NOT EXISTS dossiers134(matter TEXT PRIMARY KEY,octets INTEGER NOT NULL,vu REAL NOT NULL);
'''


# ------------------------------------------------------------------------------------------------ découpage en mots
class Decoupe:
    """Le découpage du modèle (BPE), écrit ici pour ne rien ajouter au logiciel : mêmes numéros que l'outil d'origine, vérifiés par les essais."""

    def __init__(self, fichier):
        import numpy as np
        d = np.load(str(fichier), allow_pickle=False)
        self.lettres = dict(zip(map(chr, d['lettres'].tolist()), d['numeros'].tolist()))
        self.octets, self.paires, self.rangs, self.suites = d['octets'].tolist(), d['paires'], d['rangs'], d['suites']
        ajoutes = json.loads(bytes(d['ajoutes']).decode('utf-8'))
        self.ajoutes = ajoutes
        self.coupe = re.compile('(%s)' % '|'.join((r'\s*' if x == '<mask>' else '') + re.escape(x) for x in sorted(ajoutes, key=len, reverse=True)))
        self.connues, self.mots = {}, {}

    @staticmethod
    def preparer(source, cible):
        """tokenizer.json (34 Mo de texte) → un petit fichier de nombres, lu en un instant. Écrit en une fois."""
        import numpy as np
        d = json.loads(Path(source).read_text(encoding='utf-8'))
        voc, merges = d['model']['vocab'], d['model']['merges']
        lettres = [(ord(k), v) for k, v in voc.items() if len(k) == 1]
        couples = [m if isinstance(m, list) else m.split(' ', 1) for m in merges]
        paires = np.array([(voc[a] << 20) | voc[b] for a, b in couples], np.int64)
        suites, ordre = np.array([voc[a + b] for a, b in couples], np.int32), np.argsort(paires, kind='stable')
        ajoutes = {a['content']: a['id'] for a in d['added_tokens'] if a['content']}
        tmp = Path(str(cible) + '.%s.part.npz' % secrets.token_hex(6))
        try:
            np.savez(str(tmp), lettres=np.array([x for x, _ in lettres], np.int32), numeros=np.array([y for _, y in lettres], np.int32),
                     octets=np.array([voc.get('<0x%02X>' % i, 3) for i in range(256)], np.int32), paires=paires[ordre], rangs=ordre.astype(np.int32), suites=suites[ordre],
                     ajoutes=np.frombuffer(json.dumps(ajoutes).encode('utf-8'), np.uint8))
            os.replace(tmp, cible)
        finally:
            tmp.unlink(missing_ok=True)

    def _paire(self, a, b):
        cle = (a << 20) | b
        r = self.connues.get(cle)
        if r is None:
            i = int(self.paires.searchsorted(cle))
            r = (int(self.rangs[i]), int(self.suites[i])) if i < len(self.paires) and self.paires[i] == cle else ()
            self.connues[cle] = r
        return r

    def _mot(self, mot):
        s = []
        for c in mot:
            n = self.lettres.get(c)
            s += [n] if n is not None else [self.octets[o] for o in c.encode('utf-8', 'replace')]
        while len(s) > 1:
            mieux = min(((r[0], i, r[1]) for i in range(len(s) - 1) if (r := self._paire(s[i], s[i + 1]))), default=None)
            if mieux is None:
                break
            s[mieux[1]:mieux[1] + 2] = [mieux[2]]
        return s

    def numeros(self, texte):
        out = []
        for k, part in enumerate(self.coupe.split(str(texte))):
            if not part:
                continue
            if k % 2:
                out.append(self.ajoutes.get(part) or self.ajoutes[part.lstrip()])
                continue
            part = part.replace(' ', '\u2581')
            part = part if part[0] == '\u2581' else '\u2581' + part
            for mot in re.findall('\u2581[^\u2581]*', part):
                if mot not in self.mots:
                    if len(self.mots) > 200000:
                        self.mots.clear()
                    self.mots[mot] = self._mot(mot)
                out += self.mots[mot]
        return out


# ------------------------------------------------------------------------------------------------ modèle sur ce poste
def base(state_dir):
    return Path(str(state_dir)) / DOSSIER


def moteur_present():
    """Le moteur de calcul est livré avec AxiorHub, sauf sur les Mac Intel."""
    import importlib.util
    return all(importlib.util.find_spec(n) is not None for n in ('numpy', 'onnxruntime'))


def installe(state_dir):
    if not state_dir:
        return False
    d = base(state_dir)
    return (d / MOTS).is_file() and all((d / f).is_file() and (d / f).stat().st_size == n for f, (n, _) in FICHIERS.items())


class Moteur:
    def __init__(self, dossier):
        import onnxruntime as ort
        self.decoupe = Decoupe(dossier / MOTS)
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.log_severity_level = max(1, min(6, (os.cpu_count() or 2) // 2)), 3
        o.enable_cpu_mem_arena = False          # la mémoire est rendue après chaque lot
        self.session = ort.InferenceSession(str(dossier / 'model_int8.onnx'), o, providers=['CPUExecutionProvider'])

    def encoder(self, textes, question=False):
        """Une matrice par texte, une ligne par mot, en entiers : le plus grand nombre de chaque ligne vaut 127. Un arrondi commun à toutes les lignes
        perdrait des passages (mesuré le 28 décembre 2026) ; ``_reelles`` rend à chaque ligne la longueur un."""
        import numpy as np
        suites = [[DEBUT, QUESTION if question else PASSAGE, *self.decoupe.numeros(t)[:1200], FIN] for t in textes]
        sortie, ordre = [None] * len(suites), sorted(range(len(suites)), key=lambda i: len(suites[i]))   # longueurs voisines ensemble : moins de vide à calculer
        for k in range(0, len(ordre), LOT):
            lot = ordre[k:k + LOT]
            large = max(len(suites[i]) for i in lot)
            ids = np.array([suites[i] + [MASQUE] * (large - len(suites[i])) for i in lot], np.int64)
            masque = np.array([[1] * len(suites[i]) + [0] * (large - len(suites[i])) for i in lot], np.int64)
            v = self.session.run(None, {'input_ids': ids, 'attention_mask': masque})[0]
            for i, w in zip(lot, v):
                w = w[:len(suites[i])]
                w = w / np.maximum(np.abs(w).max(axis=1, keepdims=True), 1e-9)
                sortie[i] = np.rint(w * 127).astype(np.int8)
        return sortie


_VERROU, _MOTEUR = threading.RLock(), {'dossier': None, 'moteur': None, 'minuterie': None}


def _oublier():
    with _VERROU:
        _MOTEUR.update(dossier=None, moteur=None, minuterie=None)


def moteur(state_dir):
    """Le modèle chargé, ou None s'il manque. Rendu à la machine après cinq minutes sans usage."""
    if not installe(state_dir) or not moteur_present():
        return None
    with _VERROU:
        d = base(state_dir)
        if _MOTEUR['dossier'] != str(d):
            _MOTEUR.update(moteur=Moteur(d), dossier=str(d))
        if _MOTEUR['minuterie']:
            _MOTEUR['minuterie'].cancel()
        t = threading.Timer(OISIF, _oublier)
        t.daemon = True
        t.start()
        _MOTEUR['minuterie'] = t
        return _MOTEUR['moteur']


# ------------------------------------------------------------------------------------------------ empreintes d'un dossier
def _ouvrir_base(state_dir, creer=True):
    p = base(state_dir) / 'empreintes.sqlite3'
    if not creer and not p.is_file():
        return None
    p.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(p), timeout=20)
    db.execute('PRAGMA auto_vacuum=FULL')       # la place d'un dossier vidé est rendue au disque
    db.execute('PRAGMA secure_delete=ON')
    db.executescript(SCHEMA)
    return db


def oublier_piece(state_dir, mid, source_id):
    """Pièce retirée de l'index ou remplacée : ses empreintes partent aussi. Ne lève jamais : l'index reste maître."""
    if not state_dir:
        return
    try:
        db = _ouvrir_base(state_dir, creer=False)
        if db is not None:
            try:
                db.execute('DELETE FROM mots134 WHERE matter=? AND source_id=?', (mid, source_id))
                db.commit()
            finally:
                db.close()
    except sqlite3.Error:      # base occupée : ``completer`` retire de toute façon ce qui n'est plus dans l'index
        pass


def tranches(texte):
    """[(début, fin)] d'un passage de l'index, avec recouvrement, sans couper un mot au début."""
    texte, out, i = str(texte or ''), [], 0
    while i < len(texte):
        a = texte.rfind(' ', 0, i) + 1 if i else 0
        if out and a <= out[-1][0]:            # un seul « mot » plus long qu'une tranche (adresse web, code) : on le coupe
            a = i
        b = min(len(texte), a + TRANCHE)
        if texte[a:b].strip():
            out.append((a, b))
        if b >= len(texte):
            break
        i = a + PAS if a + PAS > i else i + PAS
    if len(out) > 1:      # la dernière tranche recule jusqu'à sa pleine longueur : un texte court, sans contexte, est mal comparé
        a = len(texte) - TRANCHE
        mot = texte.rfind(' ', 0, a) + 1
        a = mot if a - mot < COURT else a
        while len(out) > 1 and a - out[-2][0] < COURT:
            del out[-2]
        out[-1] = (a if len(out) > 1 else 0, len(texte))      # à peine plus long qu'une tranche : une seule, entière
    return out


def _montre(chemin, texte):
    return str(chemin).rsplit('/', 1)[-1] + '\n' + ' '.join(texte.split())


def _signe(texte):
    return hashlib.sha256(str(texte or '').encode('utf-8', 'replace')).hexdigest()[:20]


def completer(index, mid, m, db, lignes, secondes=SECONDES, arret=None):
    """Prépare les empreintes qui manquent, passage par passage, et retire celles qui ne correspondent plus à l'index. Rend le nombre de passages restants."""
    faits = {}
    for sid, n, v, s in db.execute('SELECT DISTINCT source_id,chunk_no,version,empreinte FROM mots134 WHERE matter=?', (mid,)):
        faits[(sid, n)] = s if v == VERSION else ''
    vus = {(x[1], x[6]) for x in lignes}
    reste, fin = [x for x in lignes if faits.get((x[1], x[6])) != _signe(x[7])], time.monotonic() + secondes
    encore = {tuple(r) for r in index.db.execute('SELECT source_id,chunk_no FROM knowledge_chunks WHERE matter=?', (mid,))}
    perimes = [k for k in faits if k not in vus and k not in encore]
    if perimes:
        db.executemany('DELETE FROM mots134 WHERE matter=? AND source_id=? AND chunk_no=?', [(mid, *k) for k in perimes])
        db.commit()
    while reste and time.monotonic() < fin and not (arret and arret()):
        lot, reste = reste[:4], reste[4:]
        plan = [(x, a, b) for x in lot for a, b in tranches(x[7])]
        vecteurs = m.encoder([_montre(x[2], x[7][a:b]) for x, a, b in plan]) if plan else []
        db.executemany('DELETE FROM mots134 WHERE matter=? AND source_id=? AND chunk_no=?', [(mid, x[1], x[6]) for x in lot])
        db.executemany('INSERT OR REPLACE INTO mots134 VALUES (?,?,?,?,?,?,?,?)', [(mid, x[1], x[6], a, b, VERSION, _signe(x[7]), v.tobytes()) for (x, a, b), v in zip(plan, vecteurs)])
        db.commit()
    return len(reste)


def _alleger(db, mid):
    """Note l'usage du dossier, puis vide les moins récents au-delà du plafond."""
    octets = db.execute('SELECT COALESCE(SUM(LENGTH(vecteurs)),0) FROM mots134 WHERE matter=?', (mid,)).fetchone()[0]
    db.execute('INSERT OR REPLACE INTO dossiers134 VALUES (?,?,?)', (mid, octets, time.time()))
    total = 0
    for autre, n in db.execute('SELECT matter,octets FROM dossiers134 ORDER BY vu DESC').fetchall():
        total += n
        if total > PLAFOND and autre != mid:
            db.execute('DELETE FROM mots134 WHERE matter=?', (autre,))
            db.execute('DELETE FROM dossiers134 WHERE matter=?', (autre,))
    db.commit()


def _reelles(np, m):
    m = m.astype(np.float32)
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)


def _notes(np, question, matrices):
    """Pour chaque texte : la somme, sur les mots de la question, de la meilleure ressemblance avec un mot du texte."""
    q, out = _reelles(np, question), []
    for k in range(0, len(matrices), 256):
        lot = matrices[k:k + 256]
        ressemblance = q @ _reelles(np, np.concatenate(lot)).T
        debuts = np.cumsum([0, *(len(x) for x in lot[:-1])])
        out += np.maximum.reduceat(ressemblance, debuts, axis=1).sum(axis=0).tolist()
    return out


def proches(index, mid, question, ecartees=(), dabord=(), arret=None, bilan=None):
    """[(ligne, note, 'fenetre')] : les dix passages du dossier les plus proches de la question, mot à mot ; [] sans modèle ou en cas de panne.
    ``ecartees`` : chemins des pièces retirées par l'avocat ; ``dabord`` : pièces à préparer et à comparer en premier."""
    from .lecture132 import identifiant
    from .passages133 import _ligne
    etat = getattr(index, 'state_dir', '')
    if not hasattr(index, 'db') or identifiant(question):
        return []
    try:
        m = moteur(etat)
        if m is None:
            return []
        import numpy as np
        rang = {s: n for n, s in enumerate(dict.fromkeys(dabord))}
        lignes = [x for x in index.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? ORDER BY rowid', (mid,)) if x[2] not in ecartees]
        lignes.sort(key=lambda x: rang.get(x[1], len(rang)))
        while lignes and sum(max(1, -(-len(x[7] or '') // PAS)) for x in lignes) > TRANCHES:
            lignes = lignes[:len(lignes) * 9 // 10]
        db = _ouvrir_base(etat)
        try:
            restants = completer(index, mid, m, db, lignes, arret=arret)
            connues = {(x[1], x[6]): x for x in lignes}
            cles, matrices = [], []
            for sid, n, a, b, brut in db.execute('SELECT source_id,chunk_no,debut,fin,vecteurs FROM mots134 WHERE matter=? AND version=?', (mid, VERSION)):
                if (sid, n) in connues:
                    cles.append((sid, n, a, b))
                    matrices.append(np.frombuffer(brut, np.int8).reshape(-1, DIMENSIONS))
            _alleger(db, mid)
        finally:
            db.close()
        if bilan is not None:
            bilan.update(tranches=len(cles), restants=restants)
        if not cles:
            return []
        q = m.encoder([' '.join(str(question).split())[:2000]], question=True)[0]
        notes = _notes(np, q, matrices)
        sortie, pris = [], {}
        for i in sorted(range(len(cles)), key=lambda i: (-notes[i], i)):
            sid, n, a, b = cles[i]
            if any(min(b, y) - max(a, x) > PAS // 2 for x, y in pris.get((sid, n), ())):
                continue
            pris.setdefault((sid, n), []).append((a, b))
            sortie.append((connues[(sid, n)], a, b, notes[i]))
            if len(sortie) >= PROCHES:
                break
        vues = [[(d, min(b, d + VUE)) for d in range(a, max(a + 1, b - VUE + PAS_VUE), PAS_VUE)] for _, a, b, _ in sortie]
        plates = _notes(np, q, m.encoder([_montre(x[2], x[7][d:f]) for (x, *_), v in zip(sortie, vues) for d, f in v]))
        out, k = [], 0
        for (x, _, _, note), v in zip(sortie, vues):
            d, f = max(zip(plates[k:k + len(v)], v), key=lambda y: y[0])[1]
            k += len(v)
            out.append((_ligne(x, d, f), note, 'fenetre'))
        return out
    except Stop:
        raise
    except Exception as ex:   # noqa: BLE001 — un complément en panne ne doit jamais empêcher la recherche ; le motif est rendu, sans texte
        if bilan is not None:
            bilan['panne'] = type(ex).__name__
        return []


# ------------------------------------------------------------------------------------------------ installation
_TELE = {'en_cours': False, 'recus': 0, 'erreur': ''}
_VERROU_TELE = threading.Lock()


def etat(state_dir):
    """Pour l'écran : aucun calcul, aucun réseau."""
    return {'moteur': moteur_present(), 'installe': installe(state_dir), **{k: _TELE[k] for k in ('en_cours', 'recus', 'erreur')}, 'octets': OCTETS}


def telecharger(state_dir, ouvrir=None):
    """Télécharge les deux fichiers, vérifie taille et empreinte, prépare le découpage. ``Stop`` sinon, sans reste."""
    from .dictee56110 import DELAI_TELECHARGEMENT, _ouvrir
    d = base(state_dir)
    try:
        d.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(d).free < OCTETS + 500_000_000:
            raise Stop('espace_insuffisant')
    except OSError:
        raise Stop('stockage_indisponible') from None
    recus = 0
    for nom, (octets, sha) in FICHIERS.items():
        tmp, h, n = d / ('.%s.%s.part' % (nom, secrets.token_hex(6))), hashlib.sha256(), 0
        try:
            try:
                reponse = (ouvrir or _ouvrir)(URL % (REVISION, nom), DELAI_TELECHARGEMENT)
                with reponse, open(tmp, 'wb') as f:
                    while bloc := reponse.read(1 << 20):
                        n += len(bloc)
                        if n > octets:
                            raise Stop('empreinte_incorrecte')
                        h.update(bloc)
                        f.write(bloc)
                        _TELE['recus'] = recus + n
                    f.flush()
                    os.fsync(f.fileno())
            except Stop:
                raise
            except Exception:   # noqa: BLE001 — réseau, serveur ou disque : rien n'est gardé
                raise Stop('telechargement_impossible') from None
            if n != octets or h.hexdigest() != sha:
                raise Stop('empreinte_incorrecte')
            os.replace(tmp, d / nom)
        finally:
            tmp.unlink(missing_ok=True)
        recus += n
    Decoupe.preparer(d / 'tokenizer.json', d / MOTS)
    try:
        from .dictee56110 import SOURCE
        from .passerelle5689 import compter
        compter(state_dir, SOURCE, 'telechargement_modele', 'admis')
    except Exception:   # noqa: BLE001 — le compte des destinations est facultatif
        pass


def _fil(config, owner):
    try:
        telecharger(config['state_dir'])
        _TELE['erreur'] = ''
    except Stop as ex:
        _TELE['erreur'] = str(ex).split(':')[0]
    except Exception:   # noqa: BLE001 — l'échec est dit à l'écran
        _TELE['erreur'] = 'telechargement_impossible'
    finally:
        _TELE['en_cours'] = False
        _VERROU_TELE.release()
    try:
        from .desk import Desk
        d = Desk(config)
        try:
            d.audit('colbert134_installation', {'par': str(owner)[:120], 'revision': REVISION, 'motif': _TELE['erreur']})
        finally:
            d.db.close()
    except Exception:   # noqa: BLE001 — l'audit de fin ne masque pas l'état affiché
        pass


def installer(desk, owner):
    if not moteur_present():
        raise Stop('moteur_absent')
    if installe(desk.c['state_dir']):
        raise Stop('deja_installe')
    if not _VERROU_TELE.acquire(blocking=False):
        raise Stop('telechargement_en_cours')
    _TELE.update(en_cours=True, recus=0, erreur='')
    try:
        fil = threading.Thread(target=_fil, args=(dict(desk.c), owner), daemon=True, name='colbert134')
        fil.start()
    except Exception:   # noqa: BLE001 — fil non démarré : verrou rendu
        _TELE['en_cours'] = False
        _VERROU_TELE.release()
        raise Stop('telechargement_impossible') from None
    return fil


def retirer(desk, owner):
    """Retire le modèle et toutes les empreintes : elles ne servent à rien d'autre et se refont."""
    if _TELE['en_cours']:
        raise Stop('telechargement_en_cours')
    d = base(desk.c['state_dir'])
    _oublier()
    try:
        for f in (MOTS, *FICHIERS, 'empreintes.sqlite3', 'empreintes.sqlite3-journal'):
            (d / f).unlink(missing_ok=True)
    except OSError:
        raise Stop('stockage_indisponible') from None
    desk.audit('colbert134_retrait', {'par': str(owner)[:120]})

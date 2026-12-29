"""5.6.134 (chantier PG) : faux pilote PostgreSQL, pour essayer les discussions sans serveur.

Il se conduit comme une connexion psycopg 3 (``execute`` avec ``%s``, lignes en dictionnaires, validation automatique, erreurs du module
``psycopg.errors``), range les données dans un fichier SQLite, et REFUSE ce que PostgreSQL refuserait : INSERT OR, guillemets doubles, « ? »,
fonctions propres à SQLite, colonne de texte comparée à un nombre, regroupement incomplet, nombre pris pour un booléen, colonne ambiguë…
Il imite aussi la transaction avortée, les verrous consultatifs, les numéros automatiques, le sort d'une transaction et la coupure de la liaison.

Ce n'est PAS PostgreSQL : il ne prouve ni l'ordre exact, ni les plans, ni les verrous de lignes. Les mêmes essais tournent sur un vrai serveur avec
``AXIORHUB_PG_ESSAI``. ``Serveur.requetes`` garde chaque requête reçue, pour la relecture."""
import os
import re
import sqlite3
import sys
import threading
import time
from unittest.mock import patch

from agent import base134 as B, fils134 as F


def _erreur(nom, etat):
    return type(nom, (Exception,), {'__module__': 'psycopg.errors', 'sqlstate': etat})


Coupee = _erreur('OperationalError', None)
Syntaxe = _erreur('SyntaxError', '42601')
Typage = _erreur('UndefinedFunction', '42883')
Regroupement = _erreur('GroupingError', '42803')
Ambigue = _erreur('AmbiguousColumn', '42702')
Absente = _erreur('UndefinedTable', '42P01')
Avortee = _erreur('InFailedSqlTransaction', '25P02')
Unique = _erreur('UniqueViolation', '23505')
Occupee = _erreur('LockNotAvailable', '55P03')

_JETON = re.compile(r"\s+|'(?:[^']|'')*'|\"[^\"]*\"|%s|%%|[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|<=|>=|<>|!=|==|@@|\|\||[?%.,()=<>+*/:-]")
_INTERDITS = {'IFNULL', 'DATETIME', 'STRFTIME', 'JSON_EXTRACT', 'GROUP_CONCAT', 'ROWID', 'PRAGMA', 'GLOB', 'REPLACE', 'JULIANDAY', 'TOTAL', 'INSTR', 'PRINTF', 'IIF', '==', '?'}
_AGREGATS = {'COUNT', 'MAX', 'MIN', 'SUM', 'AVG'}
TEXTES = {c for _, colonnes, _ in F.TABLES.values() for c, d in colonnes.items() if d.startswith('TEXT')} | {'cabinet', 'cle', 'travail'}
NOMBRES = {c for v in F.ENTIERS.values() for c in v}
COLONNES = TEXTES | NOMBRES


def _jetons(sql):
    out, i = [], 0
    while i < len(sql):
        m = _JETON.match(sql, i)
        if not m:
            raise Syntaxe('caractère inattendu : %r' % sql[i:i + 20])
        i = m.end()
        if not m[0].isspace():
            out.append(m[0])
    return out


def _bloc(j, i):
    """Indice de la parenthèse qui ferme celle ouverte en ``i``."""
    n = 0
    for k in range(i, len(j)):
        n += (j[k] == '(') - (j[k] == ')')
        if n == 0:
            return k
    raise Syntaxe('parenthèse')


def _morceaux(j):
    """Coupe aux virgules de premier niveau."""
    out, n = [[]], 0
    for x in j:
        n += (x == '(') - (x == ')')
        if x == ',' and n == 0:
            out.append([])
        else:
            out[-1].append(x)
    return out


def controler(sql, valeurs):
    """Ce que PostgreSQL refuserait. ``valeurs`` : None ou la suite des paramètres."""
    j = _jetons(sql)
    h = [x.upper() for x in j]
    if any(x[0] == '"' for x in j if x != '"C"'):
        raise Syntaxe('guillemets doubles pour un texte')
    mauvais = _INTERDITS & set(h)
    if mauvais or h[:2] == ['INSERT', 'OR']:
        raise Syntaxe('tournure inconnue de PostgreSQL : %s' % (mauvais or 'INSERT OR'))
    if '%' in j:
        raise Syntaxe('« % » non doublé')
    if j.count('%s') != len(valeurs or ()):
        raise Syntaxe('%d places, %d valeurs' % (j.count('%s'), len(valeurs or ())))
    if any(isinstance(v, bool) for v in valeurs or ()):
        raise Typage('booléen dans une colonne')
    n = -1
    for i, x in enumerate(h):
        if x == '%S':
            n += 1
        if x == 'LIKE' and 'dis134_' in sql:
            raise Syntaxe('LIKE distingue les majuscules : ILIKE attendu')
        if x in ('MAX', 'MIN') and h[i + 1] == '(' and len(_morceaux(j[i + 2:_bloc(j, i + 1)])) > 1:
            raise Typage('%s à deux arguments' % x)
        if x == 'SUM' and h[i + 1] == '(' and 'CASE' not in h[i:_bloc(j, i + 1)] and {'=', '<', '>', '<>', 'AND', 'OR'} & set(h[i:_bloc(j, i + 1)]):
            raise Typage('somme de booléens')
        if j[i] in TEXTES | NOMBRES and i + 1 < len(h):
            k = i + 1
            if h[k] in ('=', '<>', '!=', '<', '>', '<=', '>='):
                _comparer(j[i], j[k + 1], (valeurs or ())[n + 1] if j[k + 1] == '%s' else None, h[:i])
            elif h[k] in ('IN', 'NOT') and '(' in h[k:k + 3]:
                o = h.index('(', k)
                if h[o + 1] != 'SELECT':
                    m = n
                    for y in j[o + 1:_bloc(j, o)]:
                        if y == '%s':
                            m += 1
                            _comparer(j[i], y, valeurs[m], ())
            avant = next((y for y in reversed(h[:i - 2 if i > 1 and h[i - 1] == '.' else i])), '')
            entre = 'BETWEEN' in h[max(0, i - 8):i]
            if avant in ('WHERE', 'AND', 'OR', 'NOT', 'WHEN') and not entre and h[k] in ('AND', 'OR', ')', 'ORDER', 'LIMIT', 'GROUP', 'THEN'):
                raise Typage('« %s » pris pour un booléen' % j[i])
    if 'GROUP' in h:
        _regrouper(j, h)
    if 'EXCLUDED' in h or 'CONFLICT' in h:
        _conflit(j, h)
    return j


def _comparer(colonne, jeton, valeur, avant):
    if 'SET' in avant and 'WHERE' not in avant:          # affectation : PostgreSQL convertit un nombre en texte
        return
    if colonne in TEXTES and colonne not in NOMBRES and (isinstance(valeur, (int, float)) or jeton[0].isdigit()):
        raise Typage('text = integer : %s' % colonne)
    if colonne in NOMBRES and colonne not in TEXTES and (isinstance(valeur, str) and not re.fullmatch(r'-?\d+', valeur) or jeton[0] == "'"):
        raise Typage('integer = text : %s' % colonne)


def _regrouper(j, h):
    for i, x in enumerate(h):
        if x != 'GROUP':
            continue
        n, debut = 0, None
        for k in range(i - 1, -1, -1):
            n += (h[k] == ')') - (h[k] == '(')
            if h[k] == 'SELECT' and n == 0:
                debut = k
                break
        fin = next((k for k in range(i, len(h)) if h[k] in ('ORDER', 'HAVING', 'LIMIT') or h[k] == ')' and h[i:k].count('(') == h[i:k].count(')')), len(h))
        par = [''.join(m) for m in _morceaux(j[i + 2:fin])]
        de = next(k for k in range(debut, i) if h[k] == 'FROM' and h[debut:k].count('(') == h[debut:k].count(')'))
        for m in _morceaux(j[debut + 1:de]):
            if m and m[0].upper() == 'DISTINCT':
                m = m[1:]
            nom = [y.upper() for y in m]
            sans = m[:nom.index('AS')] if 'AS' in nom else m
            if not (_AGREGATS & set(nom)) and ''.join(sans) not in par and any(y in COLONNES for y in sans):
                raise Regroupement('hors du regroupement : %s' % ' '.join(m))


def _conflit(j, h):
    if 'DO' not in h or h[h.index('DO') + 1] != 'UPDATE':
        return
    i = h.index('DO') + 3
    for k in range(i, len(j)):
        if j[k] in COLONNES and j[k - 1] != '.' and not (h[k + 1:k + 2] == ['='] and h[k - 1] in ('SET', ',')) and h[k - 1] not in ('RETURNING',) and 'RETURNING' not in h[i:k]:
            raise Ambigue('colonne ambiguë : %s' % j[k])


def _vers_sqlite(sql):
    s = sql.replace('%s', '?').replace('%%', '%').replace('floor(extract(epoch FROM clock_timestamp()))', "strftime('%s','now')")
    s = re.sub(r'(\w+\s*\.\s*)?mots\s*@@\s*to_tsquery\s*\(\s*\'simple\'\s*,\s*\?\s*\)', lambda m: 'faux_mots(%smots, ?)' % (m[1] or ''), s)
    s = re.sub(r"\bILIKE\b", 'LIKE', s)
    s = re.sub(r"\bESCAPE\s+''(?!')", '', s)
    s = s.replace('COLLATE "C"', '').replace('GENERATED BY DEFAULT AS IDENTITY', 'NOT NULL').replace('left(coalesce', 'faux_debut(coalesce')
    s = re.sub(r'\bAS\s+xid8\b', 'AS TEXT', s).replace('USING gin(', '(')
    s = re.sub(r'\btsvector GENERATED', 'TEXT GENERATED', s)
    if re.match(r'\s*CREATE\s+(UNIQUE\s+)?INDEX', s, re.I):
        s = s.replace(' NULLS LAST', '')
    return s


def _mots(texte):
    return re.findall(r'[^\W_]+', (texte or '').lower())


def _tsvector(_config, texte):
    return ' ' + ' '.join(sorted(set(_mots(texte)))) + ' '


def _correspond(vecteur, demande):
    termes = demande.split(' & ')
    if any(not re.fullmatch(r"'[^']+':\*", t) for t in termes):
        raise ValueError('to_tsquery')
    return int(all(any(m.startswith(t[1:-3].lower()) for m in (vecteur or '').split()) for t in termes))


class Curseur:
    def __init__(self, lignes=(), noms=(), rowcount=-1):
        self._l = [dict(zip(noms, r)) for r in lignes]
        self.description = [(n,) for n in noms] if noms else None
        self.rowcount = rowcount

    def fetchone(self):
        return self._l.pop(0) if self._l else None

    def fetchall(self):
        out, self._l = self._l, []
        return out

    def __iter__(self):
        return iter(self.fetchall())


class Serveur:
    """Un serveur, partagé par toutes ses connexions. ``panne`` : ne répond plus. ``couper`` : coupe la liaison avant ou après une requête choisie."""

    def __init__(self, chemin):
        self.chemin, self.panne, self.requetes, self.ouvertes = str(chemin), False, [], 0
        self.xid, self.sorts, self.numero, self.appele = 100, {}, 1, False
        self.verrou, self.coupures = threading.RLock(), []
        self.types = {}

    def connecter(self, p, cabinet):
        if self.panne:
            from agent.common import Stop
            raise Stop('base134_indisponible')
        self.ouvertes += 1
        return B.Base(Connexion(self), True, cabinet)

    def couper(self, motif, quand='avant', fois=1, panne=False):
        self.coupures.append([re.compile(motif, re.S), quand, fois, panne])

    def _coupure(self, sql, quand):
        for c in self.coupures:
            if c[1] == quand and c[2] > 0 and c[0].search(sql):
                c[2] -= 1
                self.panne = self.panne or c[3]
                return True
        return False


class Connexion:
    def __init__(self, serveur):
        self.s, self.closed = serveur, False
        self.cn = sqlite3.connect(serveur.chemin, timeout=5, isolation_level=None, check_same_thread=False)
        self.cn.execute('PRAGMA journal_mode=WAL')
        self.cn.execute('PRAGMA synchronous=OFF')
        self.dedans = self.avortee = False
        self.xid = None
        f = self.cn.create_function
        f('to_tsvector', 2, _tsvector, deterministic=True)
        f('faux_debut', 2, lambda t, n: (t or '')[:n], deterministic=True)
        f('faux_mots', 2, _correspond, deterministic=True)
        f('hashtextextended', 2, lambda t, g: hash((t, g)))
        for nom in ('pg_advisory_xact_lock', 'pg_advisory_xact_lock_shared'):
            f(nom, 1, lambda k: None)
            f(nom, 2, lambda a, b: None)
        f('pg_current_xact_id', 0, self._xid)
        f('current_setting', 1, lambda nom: {'server_version': 'faux pilote', 'server_version_num': '170000'}[nom])
        f('pg_xact_status', 1, lambda x: self.s.sorts.get(str(x), 'in progress'))

    def _xid(self):
        if self.xid is None:
            with self.s.verrou:
                self.s.xid += 1
                self.xid = str(self.s.xid)
            self.s.sorts[self.xid] = 'in progress'
        return self.xid

    def _finir(self, sort):
        if self.cn.in_transaction:
            self.cn.execute('COMMIT' if sort == 'committed' else 'ROLLBACK')
        if self.xid:
            self.s.sorts[self.xid] = sort
        self.dedans = self.avortee = False
        self.xid = None

    def _perdre(self):
        self.closed = True
        self._finir('aborted')
        self.cn.close()
        raise Coupee('server closed the connection unexpectedly')

    def close(self):
        if not self.closed:
            self.closed = True
            self._finir('aborted')
            self.cn.close()

    def cursor(self):
        return _Lots(self)

    def execute(self, sql, valeurs=None):
        if self.closed:
            raise Coupee('the connection is closed')
        if self.s.panne or self.s._coupure(sql, 'avant'):
            self._perdre()
        out = self._executer(sql, valeurs)
        if self.s._coupure(sql, 'apres'):
            self._perdre()
        return out

    def _executer(self, sql, valeurs):
        mot = sql.split(None, 1)[0].upper()
        if mot == 'BEGIN':
            if self.dedans:
                return Curseur()                          # PostgreSQL avertit seulement
            try:
                self.cn.execute('BEGIN' if 'REPEATABLE' in sql else 'BEGIN IMMEDIATE')
                self.cn.execute('SELECT COUNT(*) FROM sqlite_master').fetchone()
            except sqlite3.OperationalError as ex:
                raise Occupee(str(ex)) from ex
            self.dedans = True
            return Curseur()
        if mot in ('COMMIT', 'ROLLBACK'):
            self._finir('committed' if mot == 'COMMIT' and not self.avortee else 'aborted')
            return Curseur()
        if mot == 'SHOW':
            nom = sql.split()[1]
            return Curseur([({'server_version': '16.3', 'server_encoding': 'UTF8'}[nom],)], [nom], 1)
        if self.avortee:
            raise Avortee('current transaction is aborted, commands ignored until end of transaction block')
        try:
            j = controler(sql, valeurs)
            self.s.requetes.append((sql, tuple(type(v).__name__ for v in valeurs or ())))
            if 'nextval' in j:
                return self._avancer(int(valeurs[0]))
            sql, valeurs = self._numeroter(_vers_sqlite(sql), j, list(valeurs or ()))
            cur = self.cn.execute(sql, valeurs)
            lignes = cur.fetchall()
            noms = [d[0] for d in cur.description or ()]
            return Curseur(lignes, noms, len(lignes) if mot == 'SELECT' else cur.rowcount)
        except Exception as ex:
            self.avortee = self.dedans
            if isinstance(ex, sqlite3.IntegrityError):
                raise Unique(str(ex)) from ex
            if isinstance(ex, sqlite3.OperationalError):
                raise (Absente if 'no such table' in str(ex) else Occupee if 'locked' in str(ex) else Syntaxe)('%s — %s' % (ex, sql[:300])) from ex
            raise

    def _avancer(self, fin):
        with self.s.verrou:
            dernier = None
            for _ in range(max(0, fin - self.s.numero + 1)):
                dernier = self._suivant()
        return Curseur([(dernier,)], ['n'], 1)

    def _suivant(self):
        with self.s.verrou:
            if self.s.appele:
                self.s.numero += 1
            self.s.appele = True
            return self.s.numero

    def _numeroter(self, sql, j, valeurs):
        """Colonne IDENTITY : le numéro est pris au compteur, et reste pris même si la transaction est annulée."""
        if [x.upper() for x in j[:2]] != ['INSERT', 'INTO'] or j[2] != 'dis134_message':
            return sql, valeurs
        o = j.index('(')
        if 'id' in j[o:_bloc(j, o)]:
            return sql, valeurs
        if j[_bloc(j, o) + 1].upper() != 'VALUES':
            raise Syntaxe('faux pilote : INSERT … SELECT sans numéro')
        a = sql.index('(')
        b = sql.index('(', sql.upper().index('VALUES', a))
        return sql[:a + 1] + 'id,' + sql[a + 1:b + 1] + '%d,' % self._suivant() + sql[b + 1:], valeurs


class _Lots:
    def __init__(self, cx):
        self.cx = cx

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def executemany(self, sql, suite):
        for v in suite:
            self.cx.execute(sql, v)


def attendre(condition, secondes=5):
    fin = time.monotonic() + secondes
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(.02)
    return False


# ------------------------------------------------------------------------------------------------ installation d'essai
def reel():
    """Réglages du serveur d'essai (« hote:port:base:utilisateur:mot_de_passe »), ou None."""
    v = os.environ.get('AXIORHUB_PG_ESSAI', '')
    if not v:
        return None
    hote, port, base, utilisateur, mdp = v.split(':', 4)
    return {'hote': hote, 'port': port, 'base': base, 'utilisateur': utilisateur, 'mot_de_passe': mdp}


def brancher(test):
    """Faux serveur pour la durée de l'essai, ou None quand un vrai serveur est donné."""
    test.addCleanup(F.fermer)
    F._MUETS.clear()   # noqa: SLF001
    if reel():
        return None
    F._PRETES.clear()   # noqa: SLF001
    import tempfile
    t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    test.addCleanup(t.cleanup)
    s = Serveur(os.path.join(t.name, 'serveur.sqlite3'))
    p = patch('agent.base134._connecter_pg', s.connecter)
    p.start()
    test.addCleanup(p.stop)
    return s


def reglages(desk):
    r = reel() or {'hote': '127.0.0.1', 'port': '5432', 'base': 'essai', 'utilisateur': 'essai'}
    return {'moteur': 'postgresql', **B.regler(desk, r)}


def choisir(desk, discussions=True):
    """PostgreSQL déjà choisi, comme dans une installation neuve."""
    B.identite(desk)
    B.noter_choix(desk, {**reglages(desk), 'etat': 'actif', 'origine': 'neuve'})
    if discussions:
        desk.setting(F.FILS, {'moteur': 'postgresql', 'le': desk.now()})


# ------------------------------------------------------------------------------------------------ rejeu des essais écrits pour la base intégrée
_DISCUSSIONS = re.compile(r'\b(%s)\b' % '|'.join(F.TABLES))
PERMIS = {'migration_fils134.py', 'schema_present', 'ensure_schema'}      # création des tables et ancienne copie : les seuls à toucher la base intégrée


class Aiguillage:
    """À la place de ``desk.db`` : une requête d'un ESSAI sur les discussions va dans PostgreSQL ; la même venant du logiciel est une faute."""

    def __init__(self, vraie, desk):
        self.__dict__.update(_vraie=vraie, _desk=lambda: desk)      # « Desk(c).db.execute(…) » : l'essai ne garde que la connexion

    def __getattr__(self, nom):
        return getattr(self._vraie, nom)

    def __setattr__(self, nom, v):
        setattr(self._vraie, nom, v)

    def __enter__(self):
        return self._vraie.__enter__()

    def __exit__(self, *a):
        return self._vraie.__exit__(*a)

    def execute(self, sql, params=()):
        if _DISCUSSIONS.search(sql) and not re.match(r'\s*(CREATE|DROP|ALTER|PRAGMA)|.*sqlite_master', sql, re.S):
            f = sys._getframe(1)
            fichier = f.f_code.co_filename.replace('\\', '/')
            if '/tests/' in fichier:
                if re.match(r'\s*(UPDATE|DELETE FROM|SELECT .*? FROM)\s+(?!assistant_)\w+', sql, re.S):       # deux bases dans la même requête d'essai : la sous-requête est lue d'abord
                    def lire(m):
                        ids = [r[0] for r in F.fils(self._desk()).execute(m[1], params) if r[0] is not None]
                        return 'IN (%s)' % (','.join('%d' % int(x) for x in ids) or 'NULL')
                    neuf, n = re.subn(r'IN \((SELECT \w+ FROM assistant_\w+ WHERE \w+=\?)\)', lire, sql)
                    if n == 1 and '?' not in neuf:
                        return self._vraie.execute(neuf)
                sql = re.sub(r'"(assistant_\w+)"', r'\1', sql)
                sql = re.sub(r'INSERT INTO (\w+) VALUES', lambda m: 'INSERT INTO %s(%s) VALUES' % (m[1], ','.join(F.TABLES[m[1]][1])), sql)
                return F.fils(self._desk()).execute(re.sub(r'"([^"]*)"', r"'\1'", sql), params)
            if os.path.basename(fichier) not in PERMIS and f.f_code.co_name not in PERMIS:
                raise AssertionError('accès direct aux discussions : %s, ligne %d : %s' % (os.path.basename(fichier), f.f_lineno, ' '.join(sql.split())[:120]))
        return self._vraie.execute(sql, params)

    def commit(self):
        if '/tests/' in sys._getframe(1).f_code.co_filename.replace('\\', '/'):
            f = F._tenue(self._desk())   # noqa: SLF001
            if f:
                f.commit()
        self._vraie.commit()


def tout_en_postgresql(test):
    """Tout ``Desk`` ouvert pendant l'essai range ses discussions dans PostgreSQL."""
    from agent.desk import Desk
    serveur, ancien = brancher(test), Desk.__init__

    def init(self, *a, **k):
        ancien(self, *a, **k)
        if self.settings(F.FILS, None) is None:
            choisir(self)
        self.db = Aiguillage(self.db, self)
    p = patch.object(Desk, '__init__', init)
    p.start()
    test.addCleanup(p.stop)
    return serveur

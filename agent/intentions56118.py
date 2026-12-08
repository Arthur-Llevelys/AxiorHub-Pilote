"""5.6.118 (lot B, audit B07/B08) : journal d'intentions par élément pour les opérations à effets multiples.

Pour chaque élément d'un lot (fichier collé, courriel classé) : « prévu » → « commencé » (écrit et validé AVANT l'effet, l'appel distant
étant fait hors transaction) → « confirmé », « non fait » ou « incertain ». Une coupure (processus arrêté, réseau perdu) laisse l'élément
« commencé » : il n'est jamais rejoué d'office. Il apparaît « À vérifier », avec ses deux emplacements, jusqu'à ce que la personne
dise l'avoir vérifié ; tant qu'il l'est, une nouvelle opération sur le même élément est refusée (pas de relance globale non vérifiée).

Ce qui est relu pour conclure après une erreur (fonctions de constat fournies par l'appelant) : fichier — existence et ETag de la source et
de la destination ; courriel — UIDVALIDITY et UID de la source, puis la boîte de destination (Message-ID ET taille, jamais le
Message-ID seul). Un état qui ne se démontre pas reste « incertain ».
"""
from datetime import datetime, timedelta, timezone
import json

from .common import Stop

SCHEMA = '''
CREATE TABLE IF NOT EXISTS intentions56118(id INTEGER PRIMARY KEY, operation TEXT NOT NULL, acteur TEXT NOT NULL, nature TEXT NOT NULL,
  rang INTEGER NOT NULL, cle_element TEXT NOT NULL, element TEXT NOT NULL DEFAULT '{}', etat TEXT NOT NULL DEFAULT 'prevu',
  constat TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, UNIQUE(operation, rang));
CREATE INDEX IF NOT EXISTS intentions56118_a ON intentions56118(acteur, etat);
CREATE INDEX IF NOT EXISTS intentions56118_e ON intentions56118(cle_element, etat);
'''
EXPORT = ()
EXPORT_EXCLUES = (('intentions56118', 'Suivi technique du logiciel (étapes des opérations sur plusieurs éléments : emplacements et objets, sans contenu).'),)
ETATS = {'prevu': 'Prévu', 'commence': 'En cours', 'confirme': 'Fait', 'non_fait': 'Non fait', 'incertain': 'À vérifier',
         'verifie': 'Vérifié par la personne'}
OUVERTS = ('commence', 'incertain')       # éléments qui bloquent une nouvelle opération tant qu'ils ne sont pas vérifiés
DELAI_COUPURE = timedelta(minutes=2)      # « commencé » plus vieux que cela et opération close : coupure, donc « À vérifier »
_PRET = set()


def _maintenant():
    return datetime.now(timezone.utc)


def _iso(d=None):
    return (d or _maintenant()).isoformat(timespec='seconds')


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def _valider(desk):
    if desk.db.in_transaction:
        desk.db.commit()


def bloquants(desk, acteur, cles):
    """Éléments encore « en cours » ou « à vérifier » parmi ``cles`` (clé d'élément : source + emplacement)."""
    ensure_schema(desk)
    cles = [str(c) for c in cles if c]
    if not cles:
        return []
    marks = ','.join('?' * len(cles))
    return [dict(r) for r in desk.db.execute('SELECT * FROM intentions56118 WHERE acteur=? AND etat IN (%s) AND cle_element IN (%s)'
                                             % (','.join('?' * len(OUVERTS)), marks), (str(acteur), *OUVERTS, *cles))]


def exiger_libres(desk, acteur, cles):
    """Refus d'une relance tant qu'un élément d'une opération précédente n'est pas vérifié."""
    if bloquants(desk, acteur, cles):
        raise Stop('element_a_verifier')


def ouvrir(desk, acteur, nature, operation, elements):
    """``elements`` : liste de ``(cle_element, details)`` dans l'ordre du lot ; tous « prévus », validés avant le premier effet."""
    ensure_schema(desk)
    _valider(desk)
    quand = _iso()
    desk.db.executemany('INSERT OR IGNORE INTO intentions56118(operation,acteur,nature,rang,cle_element,element,etat,cree_le,maj_le) '
                        "VALUES(?,?,?,?,?,?,'prevu',?,?)",
                        [(operation, str(acteur), nature, i, str(c), json.dumps(d, ensure_ascii=False, default=str), quand, quand)
                         for i, (c, d) in enumerate(elements)])
    desk.db.commit()
    return operation


def noter(desk, operation, rang, etat, constat='', **details):
    if etat not in ETATS:
        raise ValueError(etat)
    _valider(desk)
    if details:
        row = desk.db.execute('SELECT element FROM intentions56118 WHERE operation=? AND rang=?', (operation, rang)).fetchone()
        el = json.loads(row[0] or '{}') if row else {}
        el.update(details)
        desk.db.execute('UPDATE intentions56118 SET etat=?, constat=?, element=?, maj_le=? WHERE operation=? AND rang=?',
                        (etat, str(constat)[:300], json.dumps(el, ensure_ascii=False, default=str), _iso(), operation, rang))
    else:
        desk.db.execute('UPDATE intentions56118 SET etat=?, constat=?, maj_le=? WHERE operation=? AND rang=?',
                        (etat, str(constat)[:300], _iso(), operation, rang))
    desk.db.commit()


def conclure(desk, operation, rang, constater):
    """Après une erreur sur un élément « commencé » : ``constater()`` rend 'fait', 'non_fait' ou None (indémontrable). Aucun nouvel appel
    d'écriture ; une erreur pendant le constat laisse l'élément « incertain »."""
    try:
        verdict = constater()
    except Exception:   # noqa: BLE001 — un constat impossible ne vaut ni succès ni échec
        verdict = None
    etat = {'fait': 'confirme', 'non_fait': 'non_fait'}.get(verdict, 'incertain')
    noter(desk, operation, rang, etat, {'confirme': 'constaté après l’erreur', 'non_fait': 'source intacte, destination absente'}.get(
        etat, 'état non démontrable : vérifiez les deux emplacements'))
    return etat


def clore(desk, operation):
    """Fin d'opération : les éléments jamais commencés passent « non faits »."""
    _valider(desk)
    desk.db.execute("UPDATE intentions56118 SET etat='non_fait', constat='non commencé', maj_le=? WHERE operation=? AND etat='prevu'",
                    (_iso(), operation))
    desk.db.commit()


def a_verifier(desk, acteur, nature=None, limite=50):
    """Éléments « à vérifier » de la personne : incertains, ou « commencés » depuis plus que le délai de coupure (processus arrêté)."""
    ensure_schema(desk)
    seuil = _iso(_maintenant() - DELAI_COUPURE)
    sql = ("SELECT * FROM intentions56118 WHERE acteur=? AND (etat='incertain' OR (etat='commence' AND maj_le<?))" +
           (' AND nature=?' if nature else '') + ' ORDER BY id DESC LIMIT ?')
    params = (str(acteur), seuil) + ((nature,) if nature else ()) + (int(limite),)
    out = []
    for r in desk.db.execute(sql, params):
        d = dict(r)
        d['element'] = json.loads(d['element'] or '{}')
        d['libelle'] = ETATS['incertain']
        out.append(d)
    return out


def verifie(desk, acteur, ident, cle=''):
    """La personne a vérifié les deux emplacements : l'élément ne bloque plus. Rien n'est changé dans le stockage ou la messagerie."""
    ensure_schema(desk)
    _valider(desk)
    cur = desk.db.execute("UPDATE intentions56118 SET etat='verifie', constat='vérifié par la personne', maj_le=? WHERE id=? AND acteur=? "
                          'AND etat IN (%s)' % ','.join('?' * len(OUVERTS)), (_iso(), int(ident), str(acteur), *OUVERTS))
    desk.db.commit()
    if not cur.rowcount:
        raise Stop('introuvable')
    desk.audit('intentions56118_verifie', {'id': int(ident), 'par': str(acteur)[:80]})
    return {'ok': True, 'message': 'Élément marqué comme vérifié.'}

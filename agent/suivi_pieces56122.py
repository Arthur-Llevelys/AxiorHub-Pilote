"""Reprise des copies Word depuis Aujourd'hui. Index du cabinet uniquement.

Une référence privée par personne, dossier et chemin. Pas de second moteur de tâches.
La table ne garde ni nom, ni extrait de pièce. Une alerte signale une différence
de métadonnées, sans affirmer que le contenu a changé ou que le projet est faux.
"""
from pathlib import PurePosixPath
from urllib.parse import urlencode
import json
import sqlite3

from . import acces5697, confronter56122 as C
from .common import Stop

MAX_PROJETS = 12
MAX_LIGNES = 6
SCHEMA = """
CREATE TABLE IF NOT EXISTS vs56122_suivi(
    cle TEXT PRIMARY KEY, session TEXT NOT NULL, versions TEXT NOT NULL,
    FOREIGN KEY(session) REFERENCES vs56122_sessions(id) ON DELETE CASCADE);
CREATE UNIQUE INDEX IF NOT EXISTS vs56122_suivi_session ON vs56122_suivi(session);
"""


def _cle(s):
    return C._id(s['owner'], s['matter'], s['path'])


def _etat(index, s, racines):
    rows, limite = C._liste(index, s, racines)
    pieces = {}
    for p in rows:
        key = C._id(p['path'])
        pieces[key] = p
    return pieces, limite


def versions(pieces):
    return {k: v['revision'] for k, v in pieces.items()}


def observer(desk, sid, acteur):
    """Prendre la référence à la première ouverture. Rouvrir ne vaut pas lecture."""
    s = desk.db.execute('SELECT id,owner,matter,path FROM vs56122_sessions WHERE id=? AND owner=?',
                        (sid, acteur[0])).fetchone()
    if not s or not s['matter']:
        return False
    try:
        roots = C.acces(desk, s, acteur)
        with C._index(desk) as db:
            pieces, _ = _etat(db, s, roots)
        with desk.db:
            desk.db.execute("""INSERT INTO vs56122_suivi(cle,session,versions) VALUES(?,?,?)
                ON CONFLICT(cle) DO UPDATE SET session=excluded.session""",
                            (_cle(s), sid, json.dumps(versions(pieces), sort_keys=True)))
        return True
    except (Stop, sqlite3.Error, OSError, ValueError):
        return False


def _variantes(s, anciens, courants):
    for k, p in courants.items():
        if p['revision'] != anciens.get(k):
            yield dict(piece=p['id'], nom=p['nom'], type='Nouvelle pièce' if k not in anciens else 'Nouvelle version',
                       disponible=p['disponible'], repere=C._id(s['id'], k, p['revision'], anciens.get(k)))


def alertes(desk, acteur, prefix):
    """Lecture à la demande. Appliquer le périmètre avant la limite et les totaux."""
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vs56122_suivi'").fetchone():
        return dict(lignes=[], partiel=False)
    where, params = acces5697.dossiers_autorises(desk, acteur).sql('s.matter')
    sql = """SELECT s.id,s.matter,s.owner,s.path,s.enregistre,x.versions
             FROM vs56122_suivi x JOIN vs56122_sessions s ON x.session=s.id
             WHERE s.owner=? AND (""" + where + ") ORDER BY s.updated DESC,s.rowid DESC LIMIT ?"
    rows = desk.db.execute(sql, (acteur[0], *params, MAX_PROJETS+1)).fetchall()
    lignes = []
    partiel = len(rows) > MAX_PROJETS
    if not rows:
        return dict(lignes=[], partiel=False)
    with C._index(desk) as db:
        for s in rows[:MAX_PROJETS]:
            try:
                roots = C.acces(desk, s, acteur)
                actuels, limite = _etat(db, s, roots)
                anciens = json.loads(s['versions'])
                if not isinstance(anciens, dict):
                    raise ValueError()
            except (Stop, ValueError, OSError):
                partiel = True
                continue
            partiel = partiel or limite
            for ecart in _variantes(s, anciens, actuels):
                if len(lignes) >= MAX_LIGNES:
                    return dict(lignes=lignes, partiel=True)
                url = prefix + '/documents/edit?' + urlencode(dict(vue='scindee', path=s['path'],
                      session=s['id'], matter=s['matter'])) + '#confronter=' + ecart['piece']
                # Le nom et le chemin seuls ne prouvent pas l'identité de version.
                from .suite56122 import carte_commune
                p = next(p for p in actuels.values() if p['id'] == ecart['piece'])
                # Relire les métadonnées pour cette seule ligne. La révision exclut une mise à jour concurrente de l'index.
                row = db.db.execute('SELECT etag,modified,length(CAST(text AS BLOB)),error FROM docs WHERE matter=? AND path=?',
                                    (s['matter'],p['path'])).fetchone()
                commun = ''
                if row and C._id(*row) == p['revision']:
                    commun = carte_commune(desk, s['matter'], dict(p,etag=row[0]), prefix)
                if commun:
                    ecart['reprise'] = commun
                lignes.append(dict(ecart, ouvrir=url, projet=PurePosixPath(s['path']).name, session=s['id']))
    return dict(lignes=lignes, partiel=partiel)


def vu(desk, s, acteur, repere):
    """Un clic ne classe qu'une version dans un seul projet pour la personne connectée."""
    roots = C.acces(desk, s, acteur)
    row = desk.db.execute('SELECT versions FROM vs56122_suivi WHERE cle=? AND session=?',
                          (_cle(s), s['id'])).fetchone()
    if not row:
        raise Stop('revue_modifiee')
    ancien = json.loads(row[0])
    with C._index(desk) as db:
        pieces, _ = _etat(db, s, roots)
        ecart = next((e for e in _variantes(s, ancien, pieces) if e['repere'] == repere), None)
        if not ecart:
            raise Stop('revue_modifiee')
        k = next(k for k, v in pieces.items() if v['id'] == ecart['piece'])
        nouveau = {i: ancien[i] for i in pieces if i in ancien}
        nouveau[k] = pieces[k]['revision']
    with desk.db:
        change = desk.db.execute('UPDATE vs56122_suivi SET versions=? WHERE cle=? AND session=? AND versions=?',
            (json.dumps(nouveau, sort_keys=True), _cle(s), s['id'], row[0]))
        if change.rowcount != 1:
            raise Stop('revue_modifiee')
    return {'ok': True}

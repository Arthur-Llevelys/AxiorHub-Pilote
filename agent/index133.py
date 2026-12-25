"""5.6.133 (IDX-05) : mise à jour de l'index d'un dossier. Avancement, durée restante estimée, pause, reprise, dernière page lue.

La pause vaut pour un dossier. Elle s'arrête entre deux pièces ou deux lots de calcul : ce qui est fait reste fait, la reprise continue au même endroit.
Pendant la pause, les recherches utilisent l'index tel qu'il est, et l'écran le dit."""
import json
from pathlib import PurePosixPath

from .common import Stop
from .index import DocumentIndex

PAUSE, DEBIT = 'index133:pause:', 'index133:debit'


def en_pause(desk, mid):
    return bool(desk.settings(PAUSE + mid, False))


def basculer(desk, owner, mid, pause):
    from . import pieces131 as P
    if mid not in P.autorises(desk, owner):
        raise Stop('refus')
    desk.setting(PAUSE + mid, bool(pause))
    desk.audit('index133', {'action': 'suspendre' if pause else 'reprendre', 'matter': mid, 'owner': owner})
    if not pause:
        desk.enqueue('index', {'matter': mid}, priority=60)


def noter(desk, passages, secondes):
    """Vitesse de calcul mesurée sur ce poste (passages par seconde), lissée ; une mesure trop courte ne dit rien."""
    if passages >= 24 and secondes > 0.5:
        ancien, vu = desk.settings(DEBIT, 0) or 0, passages / secondes
        desk.setting(DEBIT, round((ancien * 2 + vu) / 3 if ancien else vu, 3))


def etat(desk, mid, exclus=()):
    """{'pause', 'passages': (prêts, total), 'longues': (prêtes, total), 'secondes': reste estimé ou None, 'derniere': (pièce, page) ou None}."""
    from .passages133 import avancement
    i = DocumentIndex(desk.c['state_dir'], rag=desk.c.get('rag'))
    try:
        total = i.db.execute('SELECT COUNT(*) FROM knowledge_chunks WHERE matter=?', (mid,)).fetchone()[0]
        prets = total
        if i._semantique():
            prets = i.db.execute('SELECT COUNT(*) FROM knowledge_chunks c JOIN knowledge_embeddings e ON e.matter=c.matter AND e.source_id=c.source_id '
                                 'AND e.chunk_no=c.chunk_no AND e.model=? WHERE c.matter=?', (i.modele_embeddings(), mid)).fetchone()[0]
        longues = avancement(i, mid)
        r = i.db.execute("SELECT path,meta FROM knowledge_chunks WHERE matter=? AND kind='document' AND path NOT IN (SELECT value FROM json_each(?)) "
                         'ORDER BY indexed_at DESC,chunk_no DESC LIMIT 1', (mid, json.dumps(sorted(exclus)))).fetchone()      # une pièce retirée n'est pas nommée
    finally:
        i.db.close()
    derniere = None
    if r:
        try:
            meta = json.loads(r[1] or '{}')
        except ValueError:
            meta = {}
        derniere = (PurePosixPath(r[0]).name, meta.get('page_fin') or meta.get('page') or None)
    debit = desk.settings(DEBIT, 0) or 0
    return {'pause': en_pause(desk, mid), 'passages': (prets, total), 'longues': longues, 'derniere': derniere,
            'secondes': round((total - prets) / debit) if debit and total > prets else None}


def panneau(desk, mid, prefix, csrf, e, bouton, hidden, exclus=()):
    r = etat(desk, mid, exclus)
    (prets, total), (faites, longues) = r['passages'], r['longues']
    out = '<section><h2>Mise à jour de l’index</h2>'
    if total:
        out += '<p><span>Passages prêts pour la recherche :</span> %d / %d</p>' % (prets, total)
    if longues:
        out += '<p><span>Longues pièces préparées pour la recherche par le sens</span> %d / %d</p>' % (faites, longues)
    if r['derniere']:
        out += '<p><span>Dernière pièce lue :</span> %s%s</p>' % (e(r['derniere'][0]), ' · <span>page</span> %d' % r['derniere'][1] if r['derniere'][1] else '')
    if r['secondes'] is not None and not r['pause']:
        out += '<p><span>Calcul restant estimé sur ce poste :</span> %s</p>' % ('<span>moins d’une minute</span>' if r['secondes'] < 60 else '%d min' % round(r['secondes'] / 60))
    if r['pause']:
        out += '<p role="status">Mise à jour suspendue. Les recherches utilisent l’index tel qu’il est : une pièce récente peut manquer.</p>'
    champs = hidden('affaire', mid) + hidden('geste', 'reprendre_index' if r['pause'] else 'suspendre_index')
    return out + bouton(prefix, csrf, 'pages133', 'Reprendre la mise à jour' if r['pause'] else 'Suspendre la mise à jour', champs) + '</section>'

"""5.6.118 (lot F2, audit E01) : « À actualiser » sur les livrables du registre (``prepared_items5689``).

Une carte porte « À actualiser » quand une source utilisée par une de ses sections a changé, a été supprimée, est devenue illisible ou a
été corrigée par l'avocat. L'état est CALCULÉ à la lecture à partir des dépendances déjà présentes dans le registre — aucune seconde
bibliothèque :

* livrable structuré (``artefacts56109``) : chaque bloc et chaque ligne de tableau porte ses ``source_ids`` (versions du registre) ; une
  section commence à chaque intertitre ;
* autre livrable : liens ``prepared_source_links5689`` de nature « source » (une seule section : « Document entier »).

Une source « a changé » seulement si son CONTENU a changé : une version remplacée par une version de même empreinte (nouvelle date de
contrôle, ETag différent, fichier déplacé) n'invalide rien. Rien n'est réécrit : « Pourquoi ? » dit quelles sections sont touchées et
propose la comparaison de chaque source ; l'avocat reprend lui-même ces sections, ou dit qu'elles restent à jour (« Toujours à jour »,
mémorisé pour CET état de la source : un nouveau changement les signale de nouveau).
"""
import json
import re

from .common import Stop

MOTIFS = {'modifiee': 'source modifiée depuis', 'supprimee': 'source supprimée ou retirée', 'illisible': 'source devenue illisible',
          'corrigee': 'source corrigée par l’avocat depuis', 'non_verifiable': 'source ou version non retrouvée : à vérifier'}
ILLISIBLE = ('relecture_impossible', 'fichier_non_conforme')
INTROUVABLE = ('fichier_introuvable', 'retire_du_journal')
LIEN_VU = 'vu56118'          # « Toujours à jour » : lien du registre (item_id = document, objet = source, version = signature)
SERVICE_VU = 'actualisation56118'
DOCUMENT_ENTIER = 'Document entier'
_ID = re.compile(r'[A-Za-z0-9_@:.-]{1,300}')


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _colonne(row, nom, defaut=''):
    try:
        return row[nom]
    except (IndexError, KeyError):
        return defaut


def sections(desk, item):
    """Dépendances par section : ``[{'id', 'titre', 'blocs', 'sources'}]`` (sources dans l'ordre, sans doublon)."""
    if item['source_service'] == 'artefacts56109' and _table(desk, 'livrables_contenus56109'):
        c = desk.db.execute('SELECT payload FROM livrables_contenus56109 WHERE item_id=?', (item['id'],)).fetchone()
        if c:
            try:
                payload = json.loads(c['payload'])
            except (TypeError, ValueError):
                payload = {}
            out, courante = [], None
            for b in payload.get('blocks') or ():
                if not isinstance(b, dict):
                    continue
                if b.get('type') == 'heading' or courante is None:
                    titre = str(b.get('text') or '').strip()[:200] if b.get('type') == 'heading' else 'Début du document'
                    courante = {'id': str(b.get('id') or len(out)), 'titre': titre or 'Section', 'blocs': [], 'sources': []}
                    out.append(courante)
                courante['blocs'].append(str(b.get('id') or ''))
                ids = list(b.get('source_ids') or ())
                for r in b.get('rows') or ():
                    if isinstance(r, dict):
                        ids.extend(r.get('source_ids') or ())
                for s in ids:
                    if str(s) not in courante['sources']:
                        courante['sources'].append(str(s))
            return [s for s in out if s['sources']]
    refs = [r['source_object_id'] for r in desk.db.execute(
        "SELECT source_object_id FROM prepared_source_links5689 WHERE item_id=? AND link_kind='source' ORDER BY created, source_object_id", (item['id'],))]
    return [{'id': 'document', 'titre': DOCUMENT_ENTIER, 'blocs': [], 'sources': refs}] if refs else []


def _source_registre(desk, ref):
    """Version du registre : (motif, signature, détail) ou None (à jour, ou état non démontrable)."""
    row = desk.db.execute('SELECT * FROM prepared_items5689 WHERE id=?', (ref,)).fetchone()
    if not row:
        return None
    titre = row['title']
    erreur = str(_colonne(row, 'check_error') or '')
    if row['lifecycle'] == 'archived' or (row['production_state'] == 'partial' and str(row['state_reason']).startswith(INTROUVABLE)):
        return 'supprimee', 'supprimee:' + row['id'], {'titre': titre}
    if row['lifecycle'] == 'replaced':
        courante = desk.db.execute("SELECT * FROM prepared_items5689 WHERE document_id=? AND lifecycle='current' ORDER BY version_number DESC LIMIT 1",
                                   (row['document_id'],)).fetchone()
        if not courante:
            return 'supprimee', 'supprimee:' + row['id'], {'titre': titre}
        if row['sha256'] and courante['sha256'] == row['sha256']:
            return None                         # même contenu : une nouvelle date ou un nouvel ETag n'invalide rien
        return 'modifiee', 'modifiee:' + courante['id'], {'titre': titre, 'document_id': row['document_id'], 'avant': row['version_id'],
                                                          'apres': courante['version_id'], 'version_apres': courante['version_number']}
    if erreur.startswith(ILLISIBLE):
        return 'illisible', 'illisible:%s:%s' % (row['id'], row['sha256']), {'titre': titre}
    return None


def _source_piece(desk, ref, depuis):
    """Pièce du dossier (``source_versions5689``) : ``version_id`` seul ou ``pièce@version``."""
    if not _table(desk, 'source_versions5689'):
        return None
    version = ref.rsplit('@', 1)[-1]
    row = desk.db.execute('SELECT * FROM source_versions5689 WHERE version_id=?', (version,)).fetchone()
    if not row:
        return None
    titre = row['piece_titre'] or (row['path'].rsplit('/', 1)[-1] if row['path'] else 'Pièce')
    if row['etat'] == 'retiree':
        return 'supprimee', 'supprimee:' + version, {'titre': titre}
    if row['etat'] == 'remplacee':
        nouvelle = desk.db.execute("SELECT version_id, sha256 FROM source_versions5689 WHERE matter=? AND source_id=? AND etat='courante' ORDER BY importe_le DESC LIMIT 1",
                                   (row['matter'], row['source_id'])).fetchone()
        if nouvelle and nouvelle['sha256'] == row['sha256']:
            return None
        return 'modifiee', 'modifiee:' + (nouvelle['version_id'] if nouvelle else version), {'titre': titre}
    if depuis and _table(desk, 'assertion_events5689'):
        corr = desk.db.execute("SELECT MAX(e.at) FROM assertion_events5689 e JOIN case_assertions5689 a ON a.id=e.assertion "
                               "WHERE a.version_id=? AND e.action='corriger' AND e.at>?", (version, depuis)).fetchone()[0]
        if corr:
            return 'corrigee', 'corrigee:%s:%s' % (version, corr), {'titre': titre, 'le': corr}
    return None


def etat_source(desk, ref, depuis=''):
    ref = str(ref or '')
    if not _ID.fullmatch(ref):
        return None
    resultat = _source_registre(desk, ref) or _source_piece(desk, ref, depuis)
    if resultat:
        return resultat
    # None distinguait mal « source connue et inchangée » de « aucune source retrouvée ».
    if desk.db.execute('SELECT 1 FROM prepared_items5689 WHERE id=?', (ref,)).fetchone():
        return None
    if _table(desk, 'source_versions5689') and desk.db.execute('SELECT 1 FROM source_versions5689 WHERE version_id=?', (ref.rsplit('@', 1)[-1],)).fetchone():
        return None
    return 'non_verifiable', 'non_verifiable:' + ref, {'titre': 'Source non retrouvée'}


def _vus(desk, document_id):
    return {(r['source_object_id'], r['source_version']) for r in desk.db.execute(
        'SELECT source_object_id, source_version FROM prepared_source_links5689 WHERE link_kind=? AND item_id=?', (LIEN_VU, document_id))}


def etat(desk, item):
    """``{'a_actualiser', 'sections': [{'id', 'titre', 'sources': [{'ref', 'motif', 'libelle', 'titre', 'comparer'?}]}]}`` ; rien pour une
    version qui n'est plus la version courante (seule la courante se reprend)."""
    vide = {'a_actualiser': False, 'sections': []}
    if item['lifecycle'] != 'current':
        return vide
    deps = sections(desk, item)
    if not deps:
        return vide
    vus, cache, touchees = _vus(desk, item['document_id']), {}, []
    depuis = item['source_at'] or item['created']
    for s in deps:
        motifs = []
        for ref in s['sources']:
            if ref not in cache:
                cache[ref] = etat_source(desk, ref, depuis)
            r = cache[ref]
            if not r or (ref, r[1]) in vus:
                continue
            motif, signature, detail = r
            m = {'ref': ref, 'motif': motif, 'libelle': MOTIFS[motif], 'titre': detail.get('titre') or '', 'signature': signature}
            if motif == 'modifiee' and detail.get('document_id'):
                m['comparer'] = {'document_id': detail['document_id'], 'avant': detail['avant'], 'apres': detail['apres']}
            motifs.append(m)
        if motifs:
            touchees.append({'id': s['id'], 'titre': s['titre'], 'blocs': s['blocs'], 'sources': motifs})
    return {'a_actualiser': bool(touchees), 'sections': touchees}


def toujours_a_jour(desk, document_id, ref, signature, acteur, role=''):
    """L'avocat a relu : la section reste exacte malgré ce changement de source. Mémorisé pour CETTE signature (un nouveau changement de la
    source la signale de nouveau). Rien n'est modifié dans le livrable."""
    from . import livrables5689 as liv     # droit « valider » contrôlé par la route (livrables_web5689)
    item = desk.db.execute("SELECT * FROM prepared_items5689 WHERE document_id=? AND lifecycle='current' ORDER BY version_number DESC LIMIT 1",
                           (str(document_id),)).fetchone()
    if not item:
        raise Stop('introuvable')
    courant = next((m for s in etat(desk, item)['sections'] for m in s['sources'] if m['ref'] == str(ref)), None)
    if not courant or courant['signature'] != str(signature):
        raise Stop('version_perimee')       # la source a encore changé depuis l'affichage : relire avant de confirmer
    desk.db.execute('INSERT OR IGNORE INTO prepared_source_links5689(item_id, link_kind, source_service, source_object_id, source_version, label, created) '
                    'VALUES(?,?,?,?,?,?,?)', (item['document_id'], LIEN_VU, SERVICE_VU, str(ref)[:300], str(signature)[:300], str(acteur)[:120], liv._now()))
    desk.db.commit()
    desk.audit('livrable56118_toujours_a_jour', {'document': item['document_id'][:40], 'source': str(ref)[:80], 'par': str(acteur)[:80]})
    return {'ok': True, 'message': 'Noté : cette section reste à jour pour cet état de la source.'}

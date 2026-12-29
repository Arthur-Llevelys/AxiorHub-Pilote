"""5.6.113 (RGPD) : « Données et conservation » — durées de conservation INFORMATIVES, avertissements, actions confirmées.

Décision du cabinet : le module RGPD ne supprime RIEN de lui-même. Le tableau des durées sert au registre des traitements, à l'analyse
d'impact et aux avertissements :
- à l'échéance, AxiorHub AVERTIT : carte « Données à examiner » (Paramètres › Données et conservation) et rappel discret dans Aujourd'hui
  pour l'administrateur, avec la liste (identifiants, dates, dossier ; jamais le contenu) ;
- pour chaque catégorie, des actions EXPLICITES : « Examiner » (page où vivent ces données), « Exporter » (liste sans contenu),
  « Anonymiser » et « Supprimer » là où elles ont un sens — chacune exige une confirmation de l'administrateur qui nomme le nombre exact
  d'éléments et le caractère irréversible ; jamais d'action groupée sans elle ;
- « Purger automatiquement à l'échéance » : case par catégorie, DÉCOCHÉE par défaut, administrateur seulement, avertissement clair ;
- les dossiers et leurs pièces ne sont JAMAIS proposés à la suppression (obligation de conservation de l'avocat) : « à examiner » seulement.
Les dossiers réservés sont traités comme les autres (comptés, listés pour l'administrateur, jamais leur contenu).

Purges automatiques déjà présentes et gardées (voir ``AUTOMATIQUES``) : corbeille des discussions à expiration (décidée par le cabinet)
et des nettoyages purement techniques (reçus d'idempotence sans contenu, fichiers orphelins d'objets déjà supprimés). L'audio des réunions
abandonnées et les phrases de la traduction en direct ne sont plus effacés automatiquement (signalés « à examiner » à la place).

Réglage ``conservation56113:reglage`` = {durees: {catégorie: jours | None}, auto: {catégorie: bool}, revision}. Routes
``/api440/m56113/donnees/…`` : ``etat`` et ``liste.csv`` (GET), ``reglage`` et ``action`` (POST, CSRF, révision 409, audit sans contenu),
``document`` (GET : registre, AIPD, clause, confidentialité, en Markdown ou Word) — administrateur seulement.
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json
import shutil

from .common import Stop

CLE = 'conservation56113:reglage'
PREFIXE = 'm56113/donnees/'
ANNEE = 365
MAX_LISTE = 500
CONFIRMATIONS = {'supprimer': 'SUPPRIMER {n}', 'anonymiser': 'ANONYMISER {n}'}
AUTOMATIQUES = (
    ('Corbeille des discussions', 'purge définitive à expiration du délai de la corbeille (décidée par le cabinet, réglable dans la corbeille)'),
    ('Reçus techniques', 'reçus d’idempotence des notes (sans contenu) effacés après deux jours'),
    ('Fichiers orphelins', 'fichiers audio ou pièces dont la réunion ou la note a déjà été supprimée par son auteur'),
)


def _iso(dt):
    return dt.isoformat(timespec='seconds')


def _maintenant():
    return datetime.now(timezone.utc)


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


# ------------------------------------------------------------------------------------------------ catégories
def _liste_sql(desk, table, sql, args, fils=None):
    if not _table(desk, table):
        return []
    return [dict(r) for r in (fils(desk) if fils else desk.db).execute(sql, args).fetchall()]


def _el_courriels(desk, limite):
    return [{'id': r['mail_key'][:16], 'cle': r['mail_key'], 'date': r['updated'] or r['received'] or '', 'dossier': r['matter'] or ''}
            for r in _liste_sql(desk, 'work_items', "SELECT mail_key, matter, received, updated FROM work_items WHERE COALESCE(updated, received, '')<>'' AND COALESCE(updated, received, '')<? "
                                                  'ORDER BY updated LIMIT ?', (limite, MAX_LISTE))]


def _anon_courriels(desk, ids):
    n = 0
    for cle in ids:
        n += desk.db.execute("UPDATE work_items SET subject='[anonymisé]', sender='[anonymisé]' WHERE mail_key=?", (cle,)).rowcount
    return n


def _el_conversations(desk, limite):
    from .fils134 import en_postgresql, fils
    rows = _liste_sql(desk, 'assistant_threads', 'SELECT t.id, t.matter, t.updated FROM assistant_threads t WHERE t.updated<? '
                                                 'AND t.id NOT IN (SELECT thread_id FROM assistant_thread_owners109 WHERE deleted_at IS NOT NULL) '
                                                 'ORDER BY t.updated LIMIT ?', (limite, MAX_LISTE), fils) if en_postgresql(desk) or _table(desk, 'assistant_thread_owners109') else \
        _liste_sql(desk, 'assistant_threads', 'SELECT id, matter, updated FROM assistant_threads WHERE updated<? ORDER BY updated LIMIT ?', (limite, MAX_LISTE))
    return [{'id': r['id'], 'cle': r['id'], 'date': r['updated'], 'dossier': r['matter'] or ''} for r in rows]


def _sup_conversations(desk, ids):
    from . import discussions56109 as D
    from .fils134 import fils
    n = 0
    for tid in ids:
        if not fils(desk).in_transaction:
            fils(desk).execute('BEGIN IMMEDIATE')
        D._purger_fil(desk, tid)
        n += 1
    return n


def _el_notes(desk, limite):
    return [{'id': str(r['id']), 'cle': r['id'], 'date': r['modifie'], 'dossier': r['dossier'] or ''}
            for r in _liste_sql(desk, 'notes56113', 'SELECT id, dossier, modifie FROM notes56113 WHERE modifie<? ORDER BY modifie LIMIT ?', (limite, MAX_LISTE))]


def _sup_notes(desk, ids):
    from . import notes56113 as N
    n = 0
    for nid in ids:
        row = desk.db.execute('SELECT auteur, revision FROM notes56113 WHERE id=?', (int(nid),)).fetchone()
        if row is None:
            continue
        N.supprimer(desk, row['auteur'], 'administrateur', int(nid), row['revision'])   # au nom de l'auteur : même effacement complet
        n += 1
    return n


def _el_notes_audio(desk, limite):
    return [{'id': r['id'][:12], 'cle': r['id'], 'date': r['cree'], 'dossier': r['dossier'] or ''}
            for r in _liste_sql(desk, 'notes56113_pieces', "SELECT p.id, p.cree, n.dossier FROM notes56113_pieces p JOIN notes56113 n ON n.id=p.note "
                                                          "WHERE p.nature='audio' AND p.cree<? ORDER BY p.cree LIMIT ?", (limite, MAX_LISTE))]


def _sup_notes_audio(desk, ids):
    from . import notes56113 as N
    n = 0
    for pid in ids:
        row = desk.db.execute('SELECT p.note, n.auteur FROM notes56113_pieces p JOIN notes56113 n ON n.id=p.note WHERE p.id=?', (pid,)).fetchone()
        if row is None:
            continue
        N.supprimer_piece(desk, row['auteur'], 'administrateur', row['note'], pid)
        n += 1
    return n


def _el_reunions_audio(desk, limite):
    return [{'id': r['id'], 'cle': r['id'], 'date': r['created'], 'dossier': r['matter'] or ''}
            for r in _liste_sql(desk, 'reunions56113', "SELECT id, matter, created FROM reunions56113 WHERE audio_supprime=0 AND etat<>'abandonnee' "
                                                       "AND etat NOT IN ('enregistrement','transcription') AND created<? ORDER BY created LIMIT ?", (limite, MAX_LISTE))]


def _el_reunions_abandonnees(desk, limite):
    return [{'id': r['id'], 'cle': r['id'], 'date': r['abandonnee_le'], 'dossier': r['matter'] or ''}
            for r in _liste_sql(desk, 'reunions56113', "SELECT id, matter, abandonnee_le FROM reunions56113 WHERE etat='abandonnee' AND audio_supprime=0 "
                                                       "AND abandonnee_le<>'' AND abandonnee_le<? ORDER BY abandonnee_le LIMIT ?", (limite, MAX_LISTE))]


def _sup_reunions_audio(desk, ids):
    from . import reunions56113 as R
    n = 0
    for rid in ids:
        r = desk.db.execute('SELECT id FROM reunions56113 WHERE id=? AND audio_supprime=0', (rid,)).fetchone()
        if r is None:
            continue
        shutil.rmtree(R.racine(desk, rid), ignore_errors=True)
        desk.db.execute('UPDATE reunions56113 SET audio_supprime=1, revision=revision+1, updated=? WHERE id=?', (_iso(_maintenant()), rid))
        desk.db.commit()
        n += 1
    return n


def _el_reunions(desk, limite):
    return [{'id': r['id'], 'cle': r['id'], 'date': r['created'], 'dossier': r['matter'] or ''}
            for r in _liste_sql(desk, 'reunions56113', "SELECT id, matter, created FROM reunions56113 WHERE etat NOT IN ('enregistrement','transcription','resume') "
                                                       "AND created<? ORDER BY created LIMIT ?", (limite, MAX_LISTE))]


def _sup_reunions(desk, ids):
    from . import reunions56113 as R
    n = 0
    for rid in ids:
        if not desk.db.execute('SELECT 1 FROM reunions56113 WHERE id=?', (rid,)).fetchone():
            continue
        for table, col in (('reunions56113_morceaux', 'reunion'), ('reunions56113_notes', 'reunion'), ('reunions56113', 'id')):
            desk.db.execute('DELETE FROM %s WHERE %s=?' % (table, col), (rid,))
        desk.db.commit()
        shutil.rmtree(R.racine(desk, rid), ignore_errors=True)
        n += 1
    return n


def _el_traduction(desk, limite):
    return [{'id': str(r['id']), 'cle': r['id'], 'date': r['created'], 'dossier': ''}
            for r in _liste_sql(desk, 'traduction56113_lignes', 'SELECT id, created FROM traduction56113_lignes WHERE created<? ORDER BY created LIMIT ?', (limite, MAX_LISTE))]


def _sup_traduction(desk, ids):
    n = 0
    for i in ids:
        n += desk.db.execute('DELETE FROM traduction56113_lignes WHERE id=?', (int(i),)).rowcount
    return n


def _el_journaux(desk, limite):
    return [{'id': str(r['id']), 'cle': r['id'], 'date': r['at'], 'dossier': ''}
            for r in _liste_sql(desk, 'audit', 'SELECT id, at FROM audit WHERE at<? ORDER BY at LIMIT ?', (limite, MAX_LISTE))]


def _el_envois(desk, limite):
    return [{'id': str(r['id']), 'cle': r['id'], 'date': r['at'], 'dossier': r['dossiers'] or ''}
            for r in _liste_sql(desk, 'sorties56113', 'SELECT id, at, dossiers FROM sorties56113 WHERE at<? ORDER BY at LIMIT ?', (limite, MAX_LISTE))]


def _sup_envois(desk, ids):
    n = 0
    for i in ids:
        n += desk.db.execute('DELETE FROM sorties56113 WHERE id=?', (int(i),)).rowcount
    return n


def _el_openwebui(desk, limite):
    return [{'id': str(r['id']), 'cle': r['id'], 'date': r['created'], 'dossier': r['matter'] or ''}
            for r in _liste_sql(desk, 'openwebui_miroir_v56113', "SELECT id, matter, created FROM openwebui_miroir_v56113 WHERE created<? ORDER BY created LIMIT ?",
                                (limite, MAX_LISTE))]


def _sup_openwebui(desk, ids):
    n = 0
    for i in ids:
        n += desk.db.execute('DELETE FROM openwebui_miroir_v56113 WHERE id=?', (int(i),)).rowcount
    return n


def _el_externes(desk, limite):
    out = [{'id': 'ordalie-%s' % r['id'], 'cle': 'ordalie:%s' % r['id'], 'date': r['modifie'], 'dossier': r['dossier'] or ''}
           for r in _liste_sql(desk, 'ordalie56113_demandes', 'SELECT id, dossier, modifie FROM ordalie56113_demandes WHERE modifie<? ORDER BY modifie LIMIT ?',
                               (limite, MAX_LISTE))]
    out += [{'id': 'seances-%s' % r['id'], 'cle': 'seances:%s' % r['id'], 'date': r['modifie'], 'dossier': r['dossier'] or ''}   # 5.6.130 (lot NS)
            for r in _liste_sql(desk, 'seances56130_demandes', 'SELECT id, dossier, modifie FROM seances56130_demandes WHERE modifie<? ORDER BY modifie LIMIT ?',
                                (limite, MAX_LISTE))]
    out += [{'id': 'images-%s' % r['id'], 'cle': 'images:%s' % r['id'], 'date': r['at'], 'dossier': ''}
            for r in _liste_sql(desk, 'vision56106_transmissions', 'SELECT id, at FROM vision56106_transmissions WHERE at<? ORDER BY at LIMIT ?', (limite, MAX_LISTE))]
    return out[:MAX_LISTE]


def _sup_externes(desk, ids):
    n = 0
    for cle in ids:
        genre, _, ident = str(cle).partition(':')
        if genre == 'ordalie':
            n += desk.db.execute('DELETE FROM ordalie56113_demandes WHERE id=?', (int(ident),)).rowcount
        elif genre == 'seances':
            n += desk.db.execute('DELETE FROM seances56130_demandes WHERE id=?', (int(ident),)).rowcount
        elif genre == 'images':
            n += desk.db.execute('DELETE FROM vision56106_transmissions WHERE id=?', (int(ident),)).rowcount
    return n


def _anon_externes(desk, ids):
    n = 0
    for cle in ids:
        genre, _, ident = str(cle).partition(':')
        if genre == 'ordalie':
            n += desk.db.execute("UPDATE ordalie56113_demandes SET question='[anonymisé]', envoye='[anonymisé]', reponse='[anonymisé]', trace='{}', "
                                 "titre='[anonymisé]', remplacements='[]' WHERE id=?", (int(ident),)).rowcount
        elif genre == 'seances':
            n += desk.db.execute("UPDATE seances56130_demandes SET question='[anonymisé]', envoye='[anonymisé]', reponse='[anonymisé]', "
                                 "remplacements='[]' WHERE id=?", (int(ident),)).rowcount
    return n


def _el_dossiers(desk, limite):
    if not _table(desk, 'matter_portfolio'):
        return []
    out = []
    for r in desk.db.execute('SELECT matter, last_external_activity, last_mail_activity, last_document_activity, updated FROM matter_portfolio'):
        dernier = max(str(x or '') for x in (r['last_external_activity'], r['last_mail_activity'], r['last_document_activity'], r['updated']))
        if dernier and dernier < limite:
            out.append({'id': r['matter'], 'cle': r['matter'], 'date': dernier, 'dossier': r['matter']})
    return sorted(out, key=lambda x: x['date'])[:MAX_LISTE]


# (clé, libellé, explication d'une ligne, durée par défaut en jours ou None = jusqu'à suppression, page « Examiner »,
#  supprimer, anonymiser, base de la date (« depuis » pour l'affichage))
CATEGORIES = (
    ('courriels', 'Courriels analysés et leurs résumés', 'Fiches d’analyse des courriels (état, dossier, objet) ; les courriels restent dans la messagerie.',
     3 * ANNEE, '/courriels', None, _anon_courriels, _el_courriels),
    ('conversations', 'Conversations et mémoire de l’agent', 'Discussions de la fenêtre de l’agent et ce que le modèle en a retenu.',
     3 * ANNEE, '/assistant?vue=historique', _sup_conversations, None, _el_conversations),
    ('notes', 'Notes (texte) et pièces des notes', 'Notes prises depuis Aujourd’hui, leurs versions et leurs pièces jointes.',
     5 * ANNEE, '/aujourdhui', _sup_notes, None, _el_notes),
    ('notes_audio', 'Audio des notes vocales', 'Gardé avec la note jusqu’à sa suppression (décision actuelle du cabinet).',
     None, '/aujourdhui', _sup_notes_audio, None, _el_notes_audio),
    ('reunions_audio', 'Réunions : audio', 'Son enregistré ou importé ; la transcription et le compte rendu restent.',
     2 * ANNEE, '/reunions', _sup_reunions_audio, None, _el_reunions_audio),
    ('reunions_abandonnees', 'Réunions abandonnées : audio', 'Réunion restée « en enregistrement » sans nouveau son : son audio est à examiner.',
     7, '/reunions', _sup_reunions_audio, None, _el_reunions_abandonnees),
    ('reunions', 'Réunions : transcription et compte rendu', 'La réunion entière (le compte rendu rangé dans le dossier reste un document du dossier).',
     5 * ANNEE, '/reunions', _sup_reunions, None, _el_reunions),
    ('traduction', 'Traduction en direct', 'Phrases d’une séance : durée indicative 24 h, signalées à examiner ; la trace rangée reste.',
     1, '/traduction-directe', _sup_traduction, None, _el_traduction),
    ('journaux', 'Journaux techniques', 'Journal d’audit et traces techniques (références et nombres, jamais de contenu).',
     ANNEE, '/parametres?rubrique=poste', None, None, _el_journaux),
    ('openwebui', 'Copies vers Open WebUI', 'File des copies d’instructions vers Open WebUI ; les conversations copiées restent dans Open WebUI.',
     ANNEE, '/conversations-ia', _sup_openwebui, None, _el_openwebui),
    ('externes', 'Traces d’envoi vers Ordalie et autres services externes', 'Ce qui est parti vers Ordalie et les images transmises à un fournisseur.',
     3 * ANNEE, '/navigateur', _sup_externes, _anon_externes, _el_externes),
    ('traces_envois_externes', 'Journal des envois vers l’extérieur', 'Date, service, hôte, volume et dossier de chaque envoi ; jamais le contenu.',
     ANNEE, '/envois-externes', _sup_envois, None, _el_envois),
    ('dossiers', 'Dossiers et leurs pièces', 'Jamais supprimés par AxiorHub : un dossier sans activité est seulement signalé, l’avocat décide.',
     5 * ANNEE, '/dossiers', None, None, _el_dossiers),
)


def _el_recherches_ouvertes(desk, limite):   # 5.6.121 (lot OS) : journal des recherches ouvertes (identifiants, dates, dossier ; jamais le contenu)
    from .recherches_ouvertes56121 import elements_conservation
    return elements_conservation(desk, limite)


CATEGORIES += (('recherches_ouvertes', 'Recherches ouvertes : journal et résultats', 'Recherches en sources ouvertes faites pour un dossier (qui, quand, finalité, '
                'sources, termes) et leurs résultats rangés avec le dossier : signalées à examiner, jamais supprimées par AxiorHub.',
                3 * ANNEE, '/recherches-ouvertes', None, None, _el_recherches_ouvertes),)   # 5.6.121 (lot OS) : aucune action de suppression, aucune purge automatique
PAR_CLE = {c[0]: c for c in CATEGORIES}
JAMAIS_SUPPRIMES = ('dossiers',)


def defaut():
    return {'durees': {c[0]: c[3] for c in CATEGORIES}, 'auto': {c[0]: False for c in CATEGORIES}, 'revision': 0}


DUREES_QUEBEC = {'dossiers': 7 * ANNEE}   # 5.6.120 (lot QD, Q7) : dossiers au moins 7 ans après la fermeture (règlement B-1, r. 5, art. 18)


def defauts_profil(desk):
    """Durées par défaut du profil du cabinet : celles du Québec pour un cabinet de droit québécois (un choix enregistré l'emporte toujours)."""
    out = defaut()
    try:
        from .juridiction56120 import droit_cabinet
        if droit_cabinet(desk) == 'CA-QC':
            out['durees'].update(DUREES_QUEBEC)
    except Exception:   # noqa: BLE001 — profil illisible : durées d'origine
        pass
    return out


def reglage(desk):
    v = desk.settings(CLE, None)
    out = defauts_profil(desk)
    if isinstance(v, dict):
        for k, j in (v.get('durees') or {}).items():
            if k in PAR_CLE and (j is None or (isinstance(j, int) and j > 0)):
                out['durees'][k] = j
        for k, a in (v.get('auto') or {}).items():
            if k in PAR_CLE and k not in JAMAIS_SUPPRIMES and PAR_CLE[k][5] is not None:
                out['auto'][k] = a is True
        out['revision'] = int(v.get('revision') or 0)
    return out


def _admin(qui):
    from . import acces5697
    if acces5697.acteur_de(qui).role != 'administrateur':
        raise Stop('role_insuffisant')


def elements(desk, cle, maintenant=None, regl=None):
    """Éléments arrivés à échéance pour une catégorie : identifiants, dates, dossier (jamais le contenu). Durée « jusqu'à suppression » : aucun."""
    c = PAR_CLE[cle]
    jours = (regl or reglage(desk))['durees'][cle]
    if jours is None:
        return []
    limite = _iso((maintenant or _maintenant()) - timedelta(days=jours))
    return c[7](desk, limite)


def etat(desk, maintenant=None):
    regl = reglage(desk)
    lignes = []
    for c in CATEGORIES:
        dus = elements(desk, c[0], maintenant, regl)
        lignes.append({'cle': c[0], 'libelle': c[1], 'texte': c[2], 'duree': regl['durees'][c[0]], 'defaut': c[3], 'a_examiner': len(dus),
                       'examiner': c[4], 'supprimer': c[5] is not None and c[0] not in JAMAIS_SUPPRIMES, 'anonymiser': c[6] is not None,
                       'auto': regl['auto'][c[0]], 'auto_possible': c[5] is not None and c[0] not in JAMAIS_SUPPRIMES,
                       'apercu': [{k: x[k] for k in ('id', 'date', 'dossier')} for x in dus[:20]]})
    return {'categories': lignes, 'revision': regl['revision'], 'automatiques': [{'quoi': a, 'regle': b} for a, b in AUTOMATIQUES],
            'prochaine_purge': {x['cle']: x['a_examiner'] for x in lignes if x['auto']}}


def a_examiner(desk):
    try:
        return sum(x['a_examiner'] for x in etat(desk)['categories'])
    except Exception:   # noqa: BLE001 — l'avertissement ne bloque jamais une page
        return 0


def regler(desk, qui, data):
    _admin(qui)
    actuel = reglage(desk)
    try:
        if int(data.get('revision')) != actuel['revision']:
            raise Stop('conflit_de_revision')
    except (TypeError, ValueError):
        raise Stop('conflit_de_revision') from None
    durees, auto = dict(actuel['durees']), dict(actuel['auto'])
    for k, v in (data.get('durees') or {}).items():
        if k not in PAR_CLE:
            raise Stop('categorie_inconnue')
        if v in (None, '', 'jusqua_suppression'):
            durees[k] = None
        else:
            try:
                j = int(v)
            except (TypeError, ValueError):
                raise Stop('duree_invalide') from None
            if not 1 <= j <= 100 * ANNEE:
                raise Stop('duree_invalide')
            durees[k] = j
    for k, v in (data.get('auto') or {}).items():
        if k not in PAR_CLE:
            raise Stop('categorie_inconnue')
        if v is True and (k in JAMAIS_SUPPRIMES or PAR_CLE[k][5] is None):
            raise Stop('purge_impossible')
        auto[k] = v is True
    neuf = {'durees': durees, 'auto': auto, 'revision': actuel['revision'] + 1}
    desk.setting(CLE, neuf)
    desk.audit('conservation56113_reglage', {'auto': sorted(k for k, v in auto.items() if v), 'revision': neuf['revision']})
    return {**neuf, 'message': 'Durées de conservation enregistrées.' + (' Purge automatique activée : %s.' % ', '.join(PAR_CLE[k][1] for k, v in auto.items() if v)
                                                                          if any(auto.values()) else '')}


def action(desk, qui, data):
    """« Supprimer » ou « Anonymiser » des éléments échus d'une catégorie : confirmation exacte « SUPPRIMER n » (n = nombre d'éléments
    désignés), seulement des éléments réellement échus, jamais un dossier. Journal : catégorie et nombre, jamais le contenu."""
    _admin(qui)
    cle, genre = str(data.get('categorie') or ''), str(data.get('action') or '')
    if cle not in PAR_CLE or genre not in CONFIRMATIONS:
        raise Stop('action_inconnue')
    c = PAR_CLE[cle]
    fonction = c[5] if genre == 'supprimer' else c[6]
    if fonction is None or (genre == 'supprimer' and cle in JAMAIS_SUPPRIMES):
        raise Stop('action_impossible')
    dus = {str(x['cle']): x for x in elements(desk, cle)}
    # « tous » : tous les éléments échus de la catégorie à cet instant (le nombre confirmé doit être exactement celui-là)
    demandes = list(dus) if data.get('tous') is True else [str(x) for x in (data.get('ids') or []) if str(x)]
    if not demandes or any(x not in dus for x in demandes):
        raise Stop('elements_non_echus')
    attendu = CONFIRMATIONS[genre].format(n=len(demandes))
    if str(data.get('confirmation') or '').strip() != attendu:
        raise Stop('confirmation_requise')
    n = fonction(desk, [dus[x]['cle'] for x in demandes])
    desk.db.commit()
    desk.audit('conservation56113_' + genre, {'categorie': cle, 'nombre': n})
    return {'ok': True, 'nombre': n, 'message': ('%d élément(s) supprimé(s) définitivement.' if genre == 'supprimer' else '%d élément(s) anonymisé(s).') % n}


def maintenance(desk, stamp=None):
    """Purge automatique SEULEMENT pour les catégories cochées par l'administrateur (aucune par défaut) ; au plus une fois par jour."""
    import time
    stamp = time.time() if stamp is None else stamp
    regl = reglage(desk)
    if not any(regl['auto'].values()):
        return {}
    if stamp - float(desk.settings('auto:conservation56113', 0) or 0) < 86400:
        return {}
    desk.setting('auto:conservation56113', stamp)
    faits = {}
    for k, actif in regl['auto'].items():
        if not actif or k in JAMAIS_SUPPRIMES or PAR_CLE[k][5] is None:
            continue
        dus = elements(desk, k, regl=regl)
        if dus:
            faits[k] = PAR_CLE[k][5](desk, [x['cle'] for x in dus])
            desk.db.commit()
    if faits:
        desk.audit('conservation56113_purge_automatique', {'categories': faits})
    return faits


# ------------------------------------------------------------------------------------------------ affichage
def _duree_texte(j):
    if j is None:
        return 'jusqu’à suppression'
    if j % ANNEE == 0:
        return '%d an%s' % (j // ANNEE, 's' if j // ANNEE > 1 else '')
    return '%d jour%s' % (j, 's' if j > 1 else '')


def bandeau_html(desk, prefix, role):
    """Rappel discret dans Aujourd'hui, pour l'administrateur seulement."""
    if role != 'administrateur':
        return ''
    n = a_examiner(desk)
    if not n:
        return ''
    return ('<p class="cons113-rappel" role="status"><span>Données à examiner :</span> <span>%d élément(s) ont dépassé leur durée de conservation.</span> '
            '<a href="%s">Voir</a></p>') % (n, e(prefix + '/parametres?rubrique=donnees#donnees-examiner', quote=True))


def section_html(desk, prefix, role):
    if role != 'administrateur':
        return ''
    import secrets
    s = etat(desk)
    lignes = []
    for c in s['categories']:
        options = '<option value="jusqua_suppression"%s>jusqu’à suppression</option>' % (' selected' if c['duree'] is None else '')
        for j in sorted({1, 7, 30, 90, 180, ANNEE, 2 * ANNEE, 3 * ANNEE, 5 * ANNEE, 10 * ANNEE} | ({c['duree']} if c['duree'] else set())):
            options += '<option value="%d"%s>%s</option>' % (j, ' selected' if c['duree'] == j else '', e(_duree_texte(j)))
        auto = ('<label class="cons113-case"><input type="checkbox" name="auto_%s"%s> <span>Purger automatiquement à l’échéance</span></label>' % (
            c['cle'], ' checked' if c['auto'] else '')) if c['auto_possible'] else '<span class="ax-muted">Jamais purgé automatiquement</span>'
        lignes.append('<tr><th scope="row">%s<br><span class="ax-muted">%s</span></th><td><select name="duree_%s" aria-label="%s">%s</select></td>'
                      '<td>%s</td><td>%s</td></tr>' % (e(c['libelle']), e(c['texte']), c['cle'], e('Durée : ' + c['libelle']), options, auto,
                                                       e('%d à examiner' % c['a_examiner'])))
    examiner = []
    for c in s['categories']:
        if not c['a_examiner']:
            continue
        actions = '<a class="ax-btn ghost" href="%s">Examiner</a> <a class="ax-btn ghost" href="%s">Exporter la liste</a>' % (
            e(prefix + c['examiner'], quote=True), e(prefix + '/api440/' + PREFIXE + 'liste.csv?categorie=' + c['cle'], quote=True))
        for genre, libelle in (('anonymiser', 'Anonymiser'), ('supprimer', 'Supprimer')):
            if c[genre]:
                actions += ' <button type="button" class="ax-btn ghost" data-cons113-action="%s" data-categorie="%s" data-nombre="%d">%s</button>' % (
                    genre, c['cle'], c['a_examiner'], e(libelle))
        apercu = ''.join('<li>%s · %s%s</li>' % (e(x['id']), e(str(x['date'])[:10]), (' · ' + e(x['dossier'])) if x['dossier'] else '') for x in c['apercu'])
        examiner.append('<article class="cons113-carte" data-categorie="%s"><h4>%s : %d élément(s)</h4><ul class="cons113-apercu">%s</ul>'
                        '<p class="cons113-actions">%s</p></article>' % (e(c['cle']), e(c['libelle']), c['a_examiner'], apercu, actions))
    auto = ''.join('<li><strong>%s</strong> : %s</li>' % (e(a['quoi']), e(a['regle'])) for a in s['automatiques'])
    prochaine = ', '.join('%s : %d' % (PAR_CLE[k][1], n) for k, n in s['prochaine_purge'].items()) or 'aucune purge automatique (aucune catégorie cochée)'
    import importlib.util
    documents = '' if importlib.util.find_spec('agent.rgpd56113') is None else ''.join('<li>%s : <a href="%s">Markdown</a> · <a href="%s">Word</a></li>' % (
        e(t), e(prefix + '/api440/' + PREFIXE + 'document?type=%s&format=md' % k, quote=True), e(prefix + '/api440/' + PREFIXE + 'document?type=%s&format=docx' % k, quote=True))
        for k, t in DOCUMENTS)
    html = ('<section class="ax-card cons113" id="donnees-conservation" data-cons113 data-api="%s"><h2>Données et conservation</h2>'
            '<p class="ax-muted">Durées indicatives pour le registre des traitements, l’analyse d’impact et les avertissements. AxiorHub ne supprime rien de '
            'lui-même : à l’échéance, il signale les données à examiner ; vous décidez, élément par élément ou par catégorie, avec confirmation.</p>'
            '<form class="cons113-form" data-cons113-reglage><input type="hidden" name="revision" value="%d"><div class="table"><table class="cons113-table">'
            '<thead><tr><th>Catégorie</th><th>Durée</th><th>Purge automatique</th><th>Échues</th></tr></thead><tbody>%s</tbody></table></div>'
            '<p class="cons113-avertissement" role="note">Purge automatique : décochée par défaut. Cochée, elle efface définitivement, chaque jour, les '
            'éléments de la catégorie dont la durée est dépassée. Les dossiers et leurs pièces ne sont jamais purgés.</p>'
            '<button class="ax-btn" type="submit">Enregistrer les durées</button><p class="m5-status" role="status" data-cons113-statut></p></form>'
            '<h3 id="donnees-examiner">Données à examiner</h3>%s'
            '<p class="ax-muted">Prochaine purge automatique : %s.</p>'
            '<details class="cons113-auto"><summary>Effacements automatiques existants</summary><ul>%s</ul></details>'
            '%s'
            '<script defer src="%s"></script></section>') % (
        e(prefix + '/api440/' + PREFIXE, quote=True), s['revision'], ''.join(lignes),
        ''.join(examiner) or '<p class="ax-muted" data-cons113-rien>Aucune donnée n’a dépassé sa durée de conservation.</p>', e(prochaine), auto,
        ('<h3>Documents pour le cabinet</h3><p class="ax-muted">Aides à adapter et à valider par le cabinet (responsable du traitement), remplies '
         'avec les réglages actuels (fournisseurs activés, durées).</p><ul class="cons113-documents">%s</ul>' % documents) if documents else '',
        e(prefix + '/static/v56113-conservation.js', quote=True))
    return html.replace('<script defer', _cartes_extensions(desk, prefix) + '<script defer', 1)


def _cartes_extensions(desk, prefix):
    """Cartes « Données d’une personne » et « Envois vers l’extérieur » (module donnees_extensions56113 ; administrateur déjà vérifié)."""
    try:
        from .donnees_extensions56113 import cartes_admin_html
        return cartes_admin_html(desk, prefix)
    except Exception:   # noqa: BLE001 — la rubrique reste affichée
        return ''


DOCUMENTS = (('registre', 'Fiche de registre des traitements'), ('aipd', 'Trame d’analyse d’impact (AIPD)'),
             ('clause', 'Clause d’information pour la lettre de mission'), ('confidentialite', 'Note de confidentialité'))


def liste_csv(desk, qui, cle):
    _admin(qui)
    if cle not in PAR_CLE:
        raise Stop('categorie_inconnue')
    lignes = ['identifiant;date;dossier'] + ['%s;%s;%s' % (x['id'], str(x['date'])[:19], x['dossier']) for x in elements(desk, cle)]
    return '\n'.join(lignes) + '\n'


# ------------------------------------------------------------------------------------------------ routes
LECTURES = ('etat', 'liste.csv', 'document')
ECRITURES = ('reglage', 'action')
MESSAGES = {'role_insuffisant': 'Réservé à l’administrateur du cabinet.', 'conflit_de_revision': 'Les réglages ont changé depuis l’affichage : rechargez la page.',
            'categorie_inconnue': 'Catégorie inconnue.', 'duree_invalide': 'Durée invalide.', 'purge_impossible': 'Purge automatique impossible pour cette catégorie.',
            'action_inconnue': 'Action inconnue.', 'action_impossible': 'Cette action n’est pas proposée pour cette catégorie.',
            'elements_non_echus': 'Seuls des éléments dont la durée de conservation est dépassée peuvent être traités : rechargez la liste.',
            'confirmation_requise': 'Confirmation absente ou inexacte : rien n’a été fait.', 'origine_ou_csrf_refuse': 'Demande refusée : rechargez la page.',
            'document_inconnu': 'Document inconnu.'}
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'conflit_de_revision': '409 Conflict',
           'elements_non_echus': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role != 'administrateur':
        return False
    return (method in ('GET', 'HEAD') and reste in LECTURES) or (method == 'POST' and reste in ECRITURES)


def _out(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .reunions56113 import _corps
    from .web567 import actor
    qui = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(qui[1], method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            if reste == 'etat':
                _admin(qui)
                return _out(etat(desk))
            if reste == 'liste.csv':
                texte = liste_csv(desk, qui, str(args.get('categorie') or ''))
                return {'status': '200 OK', 'kind': 'text/csv; charset=utf-8', 'body': texte,
                        'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'attachment; filename="donnees-a-examiner.csv"')]}
            _admin(qui)
            from .rgpd56113 import telecharger
            return telecharger(desk, prefix, str(args.get('type') or ''), str(args.get('format') or 'md'))
        d = _corps(env, auth, 200_000)
        if reste == 'reglage':
            return _out(regler(desk, qui, d))
        return _out(action(desk, qui, d))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code, 'Demande refusée.')}, STATUTS.get(code, '422 Unprocessable Entity'))

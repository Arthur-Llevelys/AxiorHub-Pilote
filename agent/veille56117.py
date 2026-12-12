"""5.6.117 (lot A, A1) : veille BODACC fiable — lecture complète, annonces corrigées, état visible partout, un seul poste qui l'exécute.

Décisions (cahier des charges 5.6.117, A1) :

- **Lecture complète** : ``crm5688.verifier`` lit chaque société avec ``registres5688.annonces_completes`` (pages successives, tri stable,
  période découpée au-delà de ce que la source pagine). ``dernier_ok`` (« dernière lecture complète ») n'avance qu'après lecture de toute la
  période. Page répétée, total qui change, plafond atteint ou pause : l'ancien repère est gardé, le motif est noté sur la société
  (``partiel_motif``, ``partiel_depuis``) et l'écran dit « Lecture partielle, reprise prévue ». Les annonces déjà lues sont enregistrées
  (une procédure collective lue n'est jamais tue parce que la suite manque), sans jamais conclure que la période est vue.
- **Annonce corrigée** : chaque annonce garde l'empreinte de son contenu publié (``registres5688.empreinte``). Même identifiant, contenu
  changé, ou avis rectificatif / d'annulation qui désigne une annonce déjà relevée (``precedent``) : la version précédente est copiée dans
  ``annonces_versions56117`` avec qui l'avait vue et quand ; l'annonce passe en version suivante. Une correction importante (avis
  rectificatif ou d'annulation, famille, date, événements ou détail changés) rouvre l'alerte : ``vu_le`` est remis à vide, l'historique
  garde le traitement antérieur. Un avis rectificatif n'est jamais une seconde alerte : sa ligne porte ``corrige`` et reste hors des listes.
- **Un même abonnement partout** : l'état d'une société suivie (dernière lecture complète, prochaine vérification, lecture partielle ou
  panne) s'écrit par ``etat_html`` sur la page Veille, la fiche du contact et la fiche du dossier.
- **Plusieurs postes** : la veille est une routine partagée de la 5.6.108 (clé ``veille5688`` de ``sync56108_missions``) : un seul poste
  désigné l'exécute (les autres reçoivent « Exécutée sur un autre poste » de la garde du moteur). Après chaque passage, ce poste rend
  compte, ce qui renouvelle son **bail** sur tous les postes. Bail expiré (``BAIL_HEURES`` sans compte rendu) : les autres postes affichent
  « vérification à reprendre à l'ouverture » et proposent « Reprendre la veille sur ce poste » (reprise explicite, journalisée, jamais
  automatique). Poste désigné fermé avant l'expiration : « vérification à reprendre à son ouverture ».

Limites : aucun appel réel au BODACC ni à un second poste pendant le développement (faux clients). Le rapprochement d'un avis rectificatif
repose sur la forme des identifiants relevée sur la source le 2026-12-04 ; une forme inattendue laisse l'avis comme annonce à part.
Aucune purge n'est ajoutée : l'historique des versions n'est jamais effacé automatiquement.
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json

from .common import Stop
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)

EXPORT = (('contacts', 'annonces_relevees_versions', 'annonces_versions56117', 'desk.sqlite3', None),)
CLE_EXECUTION = 'veille5688'
BAIL_HEURES = 36
SCHEMA = '''
CREATE TABLE IF NOT EXISTS annonces_versions56117(annonce TEXT NOT NULL, version INTEGER NOT NULL, empreinte TEXT NOT NULL DEFAULT '',
  source_annonce TEXT NOT NULL DEFAULT '', famille TEXT NOT NULL DEFAULT '', type_libelle TEXT NOT NULL DEFAULT '', evenements TEXT NOT NULL DEFAULT '[]',
  detail TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '', date TEXT NOT NULL DEFAULT '', releve TEXT NOT NULL DEFAULT '', vu_par TEXT NOT NULL DEFAULT '',
  vu_le TEXT NOT NULL DEFAULT '', importante INTEGER NOT NULL DEFAULT 0, remplacee_le TEXT NOT NULL, PRIMARY KEY(annonce, version));
'''
COLONNES = {'societes5688': (('partiel_motif', "TEXT NOT NULL DEFAULT ''"), ('partiel_depuis', "TEXT NOT NULL DEFAULT ''")),
            'annonces5688': (('empreinte', "TEXT NOT NULL DEFAULT ''"), ('corrige', "TEXT NOT NULL DEFAULT ''"), ('version', 'INTEGER NOT NULL DEFAULT 1'),
                             ('corrigee_le', "TEXT NOT NULL DEFAULT ''"), ('correction', "TEXT NOT NULL DEFAULT ''"))}
CORRECTIFS = ('rectificatif', 'annulation')
_PRET = set()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def migrer(desk):
    """Migration additive et rejouable (colonnes ajoutées, table d'historique) ; jamais dans une transaction ouverte."""
    cle = (str(desk.c.get('state_dir')) if hasattr(desk, 'c') and isinstance(desk.c, dict) else '', id(desk.db))
    if cle in _PRET or desk.db.in_transaction:
        return
    import sqlite3
    for table, colonnes in COLONNES.items():
        presentes = {r[1] for r in desk.db.execute('PRAGMA table_info(%s)' % table)}
        if not presentes:
            continue
        for nom, declaration in colonnes:
            if nom in presentes:
                continue
            try:
                desk.db.execute('ALTER TABLE %s ADD COLUMN %s %s' % (table, nom, declaration))
            except sqlite3.OperationalError as ex:   # autre processus plus rapide
                if 'duplicate column' not in str(ex).lower():
                    raise
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


# ------------------------------------------------------------------------------------------------ annonces corrigées
def _importante(row, famille, date, evenements, detail):
    return (row['famille'] != famille or row['date'] != date or sorted(json.loads(row['evenements'] or '[]')) != sorted(evenements)
            or (row['detail'] or '') != (detail or ''))


def _archiver(desk, row, importante, source):
    desk.db.execute('INSERT OR IGNORE INTO annonces_versions56117(annonce,version,empreinte,source_annonce,famille,type_libelle,evenements,detail,url,date,releve,'
                    'vu_par,vu_le,importante,remplacee_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (row['annonce'], int(row['version'] or 1), row['empreinte'] or '', source, row['famille'], row['type_libelle'], row['evenements'],
                     row['detail'], row['url'], row['date'], row['releve'], row['vu_par'], row['vu_le'], 1 if importante else 0, _now()))


def enregistrer(desk, siren, nom, a, evenements):
    """Annonce relevée pour ``siren`` : « nouvelle », « corrigee » (version précédente gardée, alerte rouverte si la correction est
    importante) ou « connue ». Une seule alerte par annonce, même si plusieurs sociétés suivies y figurent."""
    from . import crm5688, registres5688
    migrer(desk)
    mark = ',%s,' % siren
    emp = registres5688.empreinte(a)
    row = desk.db.execute('SELECT * FROM annonces5688 WHERE annonce=?', (a['id'],)).fetchone()
    if row:
        if mark not in row['sirens']:
            desk.db.execute('UPDATE annonces5688 SET sirens=? WHERE annonce=?', (row['sirens'] + siren + ',', a['id']))
        if not row['empreinte']:              # ligne antérieure à la 5.6.117 : son empreinte est posée, rien n'est rouvert
            desk.db.execute('UPDATE annonces5688 SET empreinte=? WHERE annonce=?', (emp, a['id']))
            return 'connue'
        if row['empreinte'] == emp or row['corrige']:
            return 'connue'
        detail = crm5688._detail(a, siren)
        importante = _importante(row, a['famille'], a['date'], evenements, detail)
        _archiver(desk, row, importante, a['id'])
        desk.db.execute('UPDATE annonces5688 SET empreinte=?, date=?, famille=?, famille_libelle=?, type_libelle=?, evenements=?, detail=?, url=?, version=version+1, '
                        'corrigee_le=?, correction=?' + (", vu_par='', vu_le=''" if importante else '') + ' WHERE annonce=?',
                        (emp, a['date'], a['famille'], a['famille_libelle'], a['type_libelle'], json.dumps(evenements), detail, a['url'] or row['url'], _now(),
                         'Contenu modifié par le BODACC', a['id']))
        return 'corrigee'
    precedent = a.get('precedent') or ''
    orig = desk.db.execute("SELECT * FROM annonces5688 WHERE annonce=? AND corrige=''", (precedent,)).fetchone() if precedent and a.get('type') in CORRECTIFS else None
    detail = crm5688._detail(a, siren)
    desk.db.execute('INSERT INTO annonces5688(annonce,sirens,nom,date,famille,famille_libelle,type_libelle,evenements,detail,url,releve,empreinte,corrige) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (a['id'], mark, a['commercant'] or nom, a['date'], a['famille'], a['famille_libelle'], a['type_libelle'], json.dumps(evenements), detail,
                     a['url'], _now(), emp, orig['annonce'] if orig else ''))
    if orig is None:
        return 'nouvelle'
    # avis rectificatif ou d'annulation d'une annonce déjà relevée : la même alerte, rouverte, porte la correction (aucune seconde alerte)
    _archiver(desk, orig, True, a['id'])
    if mark not in orig['sirens']:
        desk.db.execute('UPDATE annonces5688 SET sirens=? WHERE annonce=?', (orig['sirens'] + siren + ',', orig['annonce']))
    desk.db.execute("UPDATE annonces5688 SET detail=?, url=?, version=version+1, corrigee_le=?, correction=?, vu_par='', vu_le='' WHERE annonce=?",
                    (detail or orig['detail'], a['url'] or orig['url'], _now(), a['type_libelle'] or ('Avis d’annulation' if a.get('type') == 'annulation' else 'Avis rectificatif'),
                     orig['annonce']))
    return 'corrigee'


def versions(desk, annonce):
    migrer(desk)
    return [dict(r) for r in desk.db.execute('SELECT * FROM annonces_versions56117 WHERE annonce=? ORDER BY version DESC', (str(annonce or ''),))]


def correction_html(a):
    """Mention d'une annonce corrigée, avec ce qui avait déjà été fait sur la version précédente (``precedente_vue``, posé par
    ``crm5688.alertes`` : rien n'est effacé)."""
    if not a.get('corrigee_le'):
        return ''
    avant = a.get('precedente_vue')
    vue = (' Version précédente vue par %s le %s.' % (avant['vu_par'], _jour(avant['vu_le']))) if avant else ''
    return '<br><small class="v117-corrigee">%s le %s (version %d).%s</small>' % (
        e(a.get('correction') or 'Corrigée par le BODACC'), e(_jour(a['corrigee_le'])), int(a.get('version') or 1), e(vue))


# ------------------------------------------------------------------------------------------------ état d'une société suivie
def _jour(iso):
    return _local(iso).strftime('%d/%m/%Y') if iso else ''


def _local(iso):
    when = datetime.fromisoformat(iso) if isinstance(iso, str) else iso
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return when.astimezone(juridiction56120.zone())
    except Exception:   # noqa: BLE001
        return when


def prochaine(desk, row, now=None):
    """Prochaine vérification possible : après une panne ou une lecture partielle, au bout du délai de nouvel essai ; après une lecture
    complète, au bout du repos ; jamais avant le prochain passage quotidien de la veille."""
    from . import crm5688
    now = now or datetime.now(timezone.utc)
    if row['echecs'] and row['dernier_essai']:
        quand = datetime.fromisoformat(row['dernier_essai']) + timedelta(seconds=crm5688.REESSAI_SECONDES)
    elif row['dernier_ok']:
        quand = datetime.fromisoformat(row['dernier_ok']) + timedelta(seconds=crm5688.REPOS_SECONDES)
    else:
        quand = now
    try:
        passage = float(desk.settings('auto:veille5688', 0) or 0)
    except (TypeError, ValueError):
        passage = 0
    if passage:
        quand = max(quand, datetime.fromtimestamp(passage + 86400, timezone.utc))
    return max(quand, now)


def etat(desk, row, now=None):
    """Texte de l'état d'une société suivie, le même sur la page Veille, la fiche du contact et celle du dossier."""
    morceaux = []
    if row['dernier_ok']:
        morceaux.append('Dernière lecture complète : %s' % _jour(row['dernier_ok']))
    else:
        morceaux.append('Pas encore lue entièrement')
    motif = row['partiel_motif'] if 'partiel_motif' in row.keys() else ''
    if row['echecs'] and motif:
        from .registres5688 import MOTIFS_PARTIELS
        morceaux.append('Lecture partielle, reprise prévue (%s)' % MOTIFS_PARTIELS.get(motif, motif))
    elif row['echecs']:
        morceaux.append('Lecture BODACC incomplète ou indisponible le %s, reprise prévue' % _jour(row['dernier_essai']))
    morceaux.append('Prochaine vérification : %s' % _local(prochaine(desk, row, now)).strftime('%d/%m/%Y vers %Hh%M'))
    return ' · '.join(morceaux)


def etat_html(desk, row, now=None):
    return '<small class="v117-etat-veille">%s</small>' % e(etat(desk, row, now))


def bloc_dossier_html(desk, prefix, sirens):
    """Fiche du dossier : pour chaque SIREN du dossier, l'abonnement de la veille tel qu'il est sur la fiche du contact."""
    from . import crm5688
    crm5688.ensure_schema(desk)
    lignes = []
    for siren, nom in sirens:
        row = desk.db.execute('SELECT * FROM societes5688 WHERE siren=? AND actif=1', (siren,)).fetchone()
        if row is None:
            continue
        lien = ('<a href="%s">%s</a>' % (e(prefix + '/contacts-crm?id=' + row['contact'], quote=True), e(row['nom'] or nom))) if row['contact'] else e(row['nom'] or nom)
        lignes.append('<li><strong>%s</strong> <span class="ax-muted">SIREN %s · veille BODACC active</span><br>%s</li>' % (lien, e(siren), etat_html(desk, row)))
    if not lignes:
        return ''
    return '<div class="v117-veille-dossier"><h3>Veille des sociétés du dossier</h3>%s<ul class="v88-list">%s</ul></div>' % (poste_html(desk), ''.join(lignes))


# ------------------------------------------------------------------------------------------------ un seul poste exécute la veille
def _missions(desk):
    from . import sync56108 as S
    if not S._table(desk.db, 'sync56108_missions') or S.espace_cabinet(desk) is None or S.desactivee(desk):
        return []
    return desk.db.execute("SELECT * FROM sync56108_missions WHERE routine=? AND etat NOT IN ('terminee','annulee') ORDER BY objet", (CLE_EXECUTION,)).fetchall()


def poste(desk, now=None):
    """{'etat': seul | ce_poste | autre_poste | poste_ferme | bail_expire, 'texte', 'reprise', 'objet'} ; jamais d'exception."""
    try:
        rows = _missions(desk)
        if not rows:
            return {'etat': 'seul', 'texte': '', 'reprise': False, 'objet': ''}
        from . import sync56108_missions as M
        if any(M.peut_executer(desk, r['objet']) for r in rows):
            return {'etat': 'ce_poste', 'texte': 'Veille partagée exécutée par ce poste.', 'reprise': False, 'objet': rows[0]['objet']}
        m = rows[0]
        lisible = M.etat_lisible(desk, m)
    except Exception:   # noqa: BLE001 — synchronisation illisible : la veille reste locale, comme avant
        return {'etat': 'seul', 'texte': '', 'reprise': False, 'objet': ''}
    now = now or datetime.now(timezone.utc)
    try:
        maj = datetime.fromisoformat(m['maj_le'])
        maj = maj if maj.tzinfo else maj.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        maj = now - timedelta(hours=BAIL_HEURES + 1)
    if now - maj > timedelta(hours=BAIL_HEURES):
        return {'etat': 'bail_expire', 'objet': m['objet'], 'reprise': True,
                'texte': '%s depuis le %s : vérification à reprendre à l’ouverture de ce poste, ou reprise ici.' % (lisible, _jour(maj))}
    if lisible.startswith('Attend le poste'):
        return {'etat': 'poste_ferme', 'objet': m['objet'], 'reprise': False, 'texte': '%s : vérification à reprendre à son ouverture.' % lisible}
    return {'etat': 'autre_poste', 'objet': m['objet'], 'reprise': False, 'texte': 'Veille partagée : %s.' % lisible.lower()}


def poste_html(desk):
    p = poste(desk)
    if p['etat'] == 'seul':
        return ''
    bouton = ('<form class="m5-form m5-inline" data-api="m5688/veille/reprendre" data-reload="1" data-confirm="Reprendre la veille des sociétés sur ce poste ? '
              'L’autre poste cessera de l’exécuter."><button class="ax-btn ghost" type="submit">Reprendre la veille sur ce poste</button></form>') if p['reprise'] else ''
    return '<p class="v117-poste" role="status">%s</p>%s' % (e(p['texte']), bouton)


def apres_passage(desk):
    """Poste exécutant : compte rendu après un passage (renouvelle le bail sur tous les postes). Jamais bloquant."""
    try:
        p = poste(desk)
        if p['etat'] == 'ce_poste':
            from . import sync56108_missions as M
            M.rendre_compte(desk, p['objet'], etat='en_cours', detail='Veille BODACC lue le %s' % _jour(_now()))
    except Exception:   # noqa: BLE001 — la veille a été faite ; le bail sera renouvelé au passage suivant
        if desk.db.in_transaction:
            desk.db.rollback()


def reprendre(desk, owner, role):
    """« Reprendre la veille sur ce poste » : seulement après expiration du bail ; explicite, journalisé."""
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    p = poste(desk)
    if not p['reprise']:
        raise Stop('bail_veille_en_cours')
    from . import sync56108_missions as M
    M.reprendre_force(desk, p['objet'], confirme=True, motif='bail de la veille des sociétés expiré : reprise par %s' % owner)
    desk.audit('veille56117_reprise', {'par': owner})
    return {'message': 'La veille des sociétés sera exécutée par ce poste à partir du prochain passage.'}

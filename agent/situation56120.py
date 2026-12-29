"""5.6.120 (lot AB) : « Situation du cabinet » (dossiers en cours, priorités et organisation du suivi) et « Situation du dossier ».

Usage quotidien (cahier 5.6.120, § 4 decies, décision du 2026-12-08) : les quatre rubriques — dossiers nécessitant une intervention,
prochaines échéances, engagements envers les clients, travaux prêts — résumées sur Aujourd'hui, détaillées à la demande, limitées à l'affaire
dans la fiche du dossier ; et quatre actions explicites :
- **Préparer une synthèse** : fiche de reprise d'un dossier (``fiche``), documents exacts (``documents``), dossier de reprise ZIP (``dossier_zip``) ;
- **Organiser un relais** : période (d'absence), affaires de la période (``affaires``), dossiers, confrère désigné, délégation (``preparer``,
  ``choisir_dossiers``, ``deleguer``) ;
- **Transmettre un dossier à un confrère** : un seul dossier, délégation limitée ou transmission définitive avec dossier de reprise
  (``preparer`` avec ``nature='transmission'``) ;
- **Consulter les interventions réalisées** : journal des actions du confrère et compte rendu (``journal``, ``compte_rendu``), reprise des droits (``clore``).

Principes :
- tout est construit par le CODE à partir des données déjà tenues par le logiciel (agenda ``agenda5634``, audiences ``audiences5688``,
  échéances ``echeances450``, tâches ``tasks``/``taches5688``, engagements ``commitments_v568``, relances ``relance56115``, envois différés
  ``envoi_file56106``, fiche ``d51_*``, documents classés ``d51_documents``, remises ``remises5697``, livrables ``prepared_items5689``,
  courriels classés ``portfolio_mail_links``) ; chaque ligne porte sa source (type, identifiant, lien dans l'application). Tout marche
  **IA en pause** ; l'IA n'ajoute au plus qu'un résumé facultatif, marqué comme tel, jamais une date ni une ligne de la fiche ;
- une date seulement proposée (échéance « À confirmer », engagement détecté, audience proposée) reste « À vérifier », jamais « confirmée » ;
- délégation : le confrère est un compte du cabinet **désigné à l'avance** (registre des accès ``membres5650`` : rubrique ``confreres``) ;
  un compte désigné ne voit QUE les dossiers de ses délégations actives (masques calculés à chaque accès, ``masques_confrere``), avec des
  droits jamais plus larges que ceux du délégant ni que les opérations choisies (``droits_confrere``) ; envoyer : jamais ; révocable
  immédiatement, expirant à la fin de la période ; chaque demande du confrère est consignée (``consigner_acces``) ;
- aucun envoi externe, aucune suppression : la clôture garde l'historique ; aucune purge.

Vocabulaire interne : un « relais » (table ``situation56120_relais``, colonne ``absence`` des autres tables) est la période organisée par le
titulaire (absence ou transmission d'un dossier). Tables ``situation56120_*`` : migration additive (``ensure_schema``), déclarées à l'export
de réversibilité (``EXPORT``).
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from urllib.parse import urlencode
import uuid
from zoneinfo import ZoneInfo

from .common import Stop

VERSION = 'situation56120/1'
OPERATIONS = {'consulter': 'Consulter les dossiers délégués et leur fiche de reprise',
              'preparer': 'Préparer : tâches, notes, documents à relire',
              'deposer': 'Déposer un brouillon dans la messagerie (jamais envoyé)'}
OPERATIONS_ORDRE = ('consulter', 'preparer', 'deposer')
DROITS_PAR_OPERATION = {'consulter': (), 'preparer': ('agenda',), 'deposer': ('deposer',)}
MARGE_DEFAUT, MARGE_MAX, DUREE_MAX_JOURS = 3, 30, 92
ETATS_ABSENCE = {'preparee': 'Organisé', 'terminee': 'Clos (droits repris)'}
NATURES = {'relais': 'Relais', 'transmission': 'Transmission d’un dossier'}
MODES_TRANSMISSION = {'limitee': 'Délégation limitée', 'definitive': 'Transmission définitive avec dossier de reprise'}
DUREE_MAX_TRANSMISSION = 366
HORIZON_DEFAUT, HORIZON_MAX = 14, 60
RUBRIQUES = (('intervention', 'Dossiers nécessitant une intervention'), ('echeances', 'Prochaines échéances'),
             ('engagements', 'Engagements envers les clients'), ('travaux', 'Travaux prêts'))
ETATS_DELEGATION = {'active': 'Active', 'programmee': 'Programmée', 'revoquee': 'Révoquée', 'expiree': 'Expirée', 'terminee': 'Close au retour'}
STATUTS = {'confirmee': 'Confirmée', 'a_verifier': 'À vérifier', 'en_cours': 'En cours', 'prevue': 'Prévue'}
TYPES = {'audience': 'Audience', 'echeance': 'Échéance', 'rendez_vous': 'Rendez-vous', 'tache': 'Travail en cours', 'engagement': 'Engagement envers le client',
         'relance': 'Relance prévue', 'envoi_differe': 'Envoi différé'}
CATEGORIES_DOCUMENTS = (('conclusions', 'Dernières conclusions'), ('decision', 'Décisions'), ('calendrier', 'Calendrier de procédure'),
                        ('accuse', 'Accusés et messages RPVA'), ('piece', 'Pièces utiles'), ('brouillon', 'Brouillons préparés'))
MAX_ZIP_FICHIER, MAX_ZIP_TOTAL = 25 * 1024 * 1024, 200 * 1024 * 1024
JOURNAL_GET_SECONDES = 600

MESSAGES = {
    'route_inconnue': 'Route inconnue.',
    'role_insuffisant': 'Action réservée à l’avocat titulaire ou à l’administrateur du cabinet.',
    'reglages_requis': 'Désigner ou retirer un confrère est réservé à l’administrateur (droit « Réglages du cabinet »).',
    'compte_confrere': 'Un confrère désigné n’organise pas de relais et ne délègue pas : il intervient seulement dans les dossiers qui lui sont confiés.',
    'periode_invalide': 'Période invalide : indiquez une date de début et une date de fin (AAAA-MM-JJ), la fin après le début, au plus 92 jours.',
    'periode_passee': 'La période est déjà terminée : choisissez une fin aujourd’hui ou plus tard.',
    'marge_invalide': 'Marge invalide : entre 0 et 30 jours après le retour.',
    'absence_introuvable': 'Relais introuvable.',
    'absence_close': 'Ce relais est clos : les droits ont été repris. Organisez-en un nouveau si besoin.',
    'nature_invalide': 'Action invalide : « relais » ou « transmission » d’un dossier.',
    'mode_invalide': 'Choisissez « délégation limitée » ou « transmission définitive ».',
    'transmission_un_dossier': 'Une transmission porte sur un seul dossier.',
    'horizon_invalide': 'Horizon invalide : entre 1 et 60 jours.',
    'version_perimee': 'Ce relais a été modifié entre-temps (autre onglet ou autre session) : rechargez avant de recommencer.',
    'dossier_introuvable': 'Dossier introuvable.',
    'dossiers_requis': 'Choisissez au moins un dossier.',
    'dossier_hors_absence': 'Ce dossier ne fait pas partie du relais : ajoutez-le d’abord à la liste des dossiers.',
    'confrere_non_designe': 'Ce compte n’est pas un confrère désigné : désignez-le d’abord dans Paramètres › Droits et accès.',
    'confrere_invalide': 'Compte invalide : choisissez un compte avocat ou assistant(e) du cabinet, autre que le vôtre (jamais un administrateur).',
    'confrere_deja_designe': 'Ce compte est déjà désigné.',
    'operations_invalides': 'Opérations invalides : « Consulter » est toujours compris ; « Préparer » et « Déposer un brouillon » sont facultatifs ; '
                            'l’envoi n’est jamais délégué.',
    'operation_hors_regle': 'Opération non permise pour ce confrère par la règle des Paramètres.',
    'operation_hors_droits': 'Vous ne pouvez pas déléguer une opération que vos propres droits ne permettent pas.',
    'delegation_introuvable': 'Délégation introuvable.',
    'delegation_deja_close': 'Cette délégation est déjà révoquée, expirée ou close.',
    'cle_invalide': 'Demande sans clé valide : rechargez la page.',
    'cle_deja_utilisee': 'Cette clé a déjà servi pour une autre demande : rechargez la page.',
    'ia_en_pause': 'L’IA est en pause : la fiche de reprise reste complète sans résumé ; reprenez l’IA pour demander un résumé facultatif.',
    'ia_indisponible': 'Résumé impossible pour l’instant (modèle indisponible) : la fiche de reprise reste complète sans lui.',
    'export_vide': 'Aucun document à mettre dans le dossier de reprise.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : réessayez dans un instant.',
    'json_requis': 'Requête invalide (JSON attendu).',
    'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.',
}
STATUTS_HTTP = {'route_inconnue': '404 Not Found', 'absence_introuvable': '404 Not Found', 'dossier_introuvable': '404 Not Found',
                'delegation_introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'reglages_requis': '403 Forbidden',
                'compte_confrere': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
                'cle_deja_utilisee': '409 Conflict', 'absence_close': '409 Conflict', 'delegation_deja_close': '409 Conflict',
                'ia_en_pause': '503 Service Unavailable', 'ia_indisponible': '503 Service Unavailable',
                'controle_acces_indisponible': '503 Service Unavailable'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS situation56120_confreres(compte TEXT PRIMARY KEY, nom TEXT NOT NULL DEFAULT '', operations TEXT NOT NULL DEFAULT '["consulter","preparer"]',
  etat TEXT NOT NULL DEFAULT 'designe', designe_par TEXT NOT NULL, designe_le TEXT NOT NULL, retire_par TEXT NOT NULL DEFAULT '', retire_le TEXT NOT NULL DEFAULT '',
  maj_le TEXT NOT NULL, ordre_professionnel TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS situation56120_relais(id TEXT PRIMARY KEY, titulaire TEXT NOT NULL, role TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL,
  marge INTEGER NOT NULL DEFAULT 3, fuseau TEXT NOT NULL DEFAULT 'Europe/Paris', etat TEXT NOT NULL, dossiers TEXT NOT NULL DEFAULT '[]', cle TEXT NOT NULL DEFAULT '',
  revision INTEGER NOT NULL DEFAULT 1, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, close_le TEXT NOT NULL DEFAULT '', close_par TEXT NOT NULL DEFAULT '',
  nature TEXT NOT NULL DEFAULT 'relais', mode TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS situation56120_relais_t ON situation56120_relais(titulaire, etat);
CREATE TABLE IF NOT EXISTS situation56120_dossiers(absence TEXT NOT NULL, dossier TEXT NOT NULL, client_informe INTEGER NOT NULL DEFAULT 0,
  client_informe_le TEXT NOT NULL DEFAULT '', client_informe_par TEXT NOT NULL DEFAULT '', resume_ia TEXT NOT NULL DEFAULT '', resume_ia_le TEXT NOT NULL DEFAULT '',
  resume_ia_modele TEXT NOT NULL DEFAULT '', PRIMARY KEY(absence, dossier));
CREATE TABLE IF NOT EXISTS situation56120_delegations(id TEXT PRIMARY KEY, absence TEXT NOT NULL DEFAULT '', titulaire TEXT NOT NULL, role_titulaire TEXT NOT NULL,
  confrere TEXT NOT NULL, dossiers TEXT NOT NULL, operations TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL, fuseau TEXT NOT NULL DEFAULT 'Europe/Paris',
  etat TEXT NOT NULL, cle TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, cree_par TEXT NOT NULL, revoquee_le TEXT NOT NULL DEFAULT '',
  revoquee_par TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS situation56120_delegations_c ON situation56120_delegations(confrere, etat);
CREATE INDEX IF NOT EXISTS situation56120_delegations_a ON situation56120_delegations(absence);
CREATE TABLE IF NOT EXISTS situation56120_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT NOT NULL, compte TEXT NOT NULL, action TEXT NOT NULL,
  absence TEXT NOT NULL DEFAULT '', delegation TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', methode TEXT NOT NULL DEFAULT '',
  chemin TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '{}', verifie_le TEXT NOT NULL DEFAULT '', verifie_par TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS situation56120_journal_d ON situation56120_journal(delegation, id);
CREATE INDEX IF NOT EXISTS situation56120_journal_c ON situation56120_journal(compte, id);
CREATE TABLE IF NOT EXISTS situation56120_meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
'''
# Export de réversibilité (``export5688.MODULES_DECLARANTS``) : (famille, nom, table, base, colonne du dossier)
EXPORT = (('situation', 'relais_organises', 'situation56120_relais', 'desk.sqlite3', None),
          ('absence', 'dossiers_de_reprise', 'situation56120_dossiers', 'desk.sqlite3', 'dossier'),
          ('situation', 'delegations_a_un_confrere', 'situation56120_delegations', 'desk.sqlite3', None),
          ('situation', 'journal_des_interventions', 'situation56120_journal', 'desk.sqlite3', 'dossier'),
          ('situation', 'confreres_designes', 'situation56120_confreres', 'desk.sqlite3', None))
# Résolution du dossier à l'export (``export56108.RESOLVEURS``) : listes JSON de dossiers ; journal : une ligne par dossier
RESOLVEURS = {'situation56120_relais': ('json', 'dossiers'), 'situation56120_delegations': ('json', 'dossiers'),
              'situation56120_dossiers': ('colonne', 'dossier', False), 'situation56120_journal': ('colonne', 'dossier', False)}
EXPORT_EXCLUES = (('situation56120_meta', 'Emplacement technique du registre des dossiers, relu par le contrôle des accès (5.6.120) : aucun contenu du cabinet.'),)

_PRET = set()
_VUS = {}
_VERROU = threading.Lock()
ISO_DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
CLE = re.compile(r'^[A-Za-z0-9-]{8,64}$')
IDENT = re.compile(r'^[A-Za-z0-9_-]{1,80}$')


def maintenant():
    """Instant présent (UTC) ; remplacé par les essais pour simuler une date."""
    return datetime.now(timezone.utc)


def _iso():
    return maintenant().isoformat(timespec='seconds')


def message(code):
    code = str(code or '').split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


# ------------------------------------------------------------------------------------------------ schéma
def ensure_schema(desk):
    """Migration additive et rejouable (aucune table réécrite ni supprimée) ; note l'emplacement du registre des dossiers pour le contrôle
    des accès (``masques_confrere`` ne reçoit que le dossier d'état)."""
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle not in _PRET and pret(desk):   # tables déjà là : aucune écriture (un affichage ne doit pas écrire)
        if len(_PRET) > 256:
            _PRET.clear()
        _PRET.add(cle)
    if cle not in _PRET:
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        colonnes = {r[1] for r in desk.db.execute('PRAGMA table_info(situation56120_confreres)')}
        if 'ordre_professionnel' not in colonnes:   # ajout sans réécriture (champ libre, quel que soit l'ordre ou le pays)
            desk.db.execute("ALTER TABLE situation56120_confreres ADD COLUMN ordre_professionnel TEXT NOT NULL DEFAULT ''")
        desk.db.commit()
        if len(_PRET) > 256:
            _PRET.clear()
        _PRET.add(cle)
    meta = json.dumps({'matters_file': str(desk.c.get('matters_file') or ''), 'roots': list((desk.c.get('nextcloud') or {}).get('roots') or [])},
                      sort_keys=True)
    try:
        row = desk.db.execute("SELECT valeur FROM situation56120_meta WHERE cle='registre'").fetchone()
        if (row[0] if row else None) != meta and desk.c.get('matters_file'):
            desk.db.execute("INSERT OR REPLACE INTO situation56120_meta(cle,valeur) VALUES('registre',?)", (meta,))
            desk.db.commit()
    except sqlite3.Error:
        pass


TABLES = ('situation56120_confreres', 'situation56120_relais', 'situation56120_dossiers', 'situation56120_delegations', 'situation56120_journal',
          'situation56120_meta')


def pret(desk):
    """Vrai si les tables du module existent déjà (lecture seule, avec la colonne ajoutée en dernier)."""
    try:
        noms = {r[0] for r in desk.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'situation56120_%'")}
        if not set(TABLES) <= noms:
            return False
        return 'ordre_professionnel' in {r[1] for r in desk.db.execute('PRAGMA table_info(situation56120_confreres)')}
    except sqlite3.Error:
        return False


def _rows(desk, sql, args=()):
    """Lecture d'une source facultative : table ou colonne absente (fonction jamais utilisée) → aucune ligne."""
    try:
        return [dict(r) for r in desk.db.execute(sql, tuple(args))]
    except sqlite3.OperationalError as ex:
        if 'no such' in str(ex):
            return []
        raise


def _json(value, defaut):
    try:
        out = json.loads(value or '')
        return out if isinstance(out, type(defaut)) else defaut
    except (TypeError, ValueError):
        return defaut


# ------------------------------------------------------------------------------------------------ acteurs, dossiers, dates
def acteur_de(acteur):
    from .acces5697 import acteur_de as a
    return a(acteur)


def _registre(state_dir):
    from . import membres5650
    return membres5650.load(state_dir)


def est_confrere(state_dir, compte):
    """Vrai pour un compte désigné comme confrère (registre des accès, relu à chaque appel)."""
    try:
        return str(compte or '') in (_registre(state_dir).get('confreres') or ())
    except Stop:
        return False


def _exiger_titulaire(desk, a):
    if est_confrere(desk.c['state_dir'], a.compte):
        raise Stop('compte_confrere')
    if a.role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')


def fuseau_de(desk, compte):
    try:
        from .acces5683 import today_of
        nom = today_of(desk, compte)[1]
        ZoneInfo(nom)
        return nom
    except Exception:   # noqa: BLE001
        return _fuseau_defaut(desk, compte)


def _fuseau_defaut(desk=None, compte=None):
    """5.6.120 : fuseau du cabinet (profil ``juridiction56120`` : personne, réglage du calendrier, droit du cabinet), jamais un fuseau en dur."""
    try:
        from .juridiction56120 import fuseau
        return fuseau(desk, compte)
    except Exception:   # noqa: BLE001
        from .juridiction56120 import FUSEAU_PAR_DEFAUT
        return FUSEAU_PAR_DEFAUT


def jour(fuseau):
    try:
        return maintenant().astimezone(ZoneInfo(fuseau or _fuseau_defaut())).date()
    except Exception:   # noqa: BLE001
        return maintenant().astimezone(ZoneInfo(_fuseau_defaut())).date()


def _date(value, code='periode_invalide'):
    v = str(value or '').strip()[:10]
    if not ISO_DATE.match(v):
        raise Stop(code)
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise Stop(code) from None


def _bornes_utc(debut, fin_incluse, fuseau):
    """Instants UTC (ISO) de début de ``debut`` et de fin de ``fin_incluse`` (minuit du lendemain, exclu) dans le fuseau."""
    z = ZoneInfo(fuseau or _fuseau_defaut())
    a = datetime(debut.year, debut.month, debut.day, tzinfo=z).astimezone(timezone.utc)
    lendemain = fin_incluse + timedelta(days=1)
    b = datetime(lendemain.year, lendemain.month, lendemain.day, tzinfo=z).astimezone(timezone.utc)
    return a, b


def _local(valeur, fuseau):
    """Date et heure locales lisibles d'un instant ISO (ou d'une date seule)."""
    v = str(valeur or '')
    if ISO_DATE.match(v[:10]) and len(v) <= 10:
        return v[:10]
    try:
        d = datetime.fromisoformat(v.replace('Z', '+00:00'))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(ZoneInfo(fuseau or _fuseau_defaut())).strftime('%Y-%m-%d %H:%M')
    except ValueError:
        return v[:16]


def _matters(desk):
    from .common import load_matters
    return {m['id']: m for m in load_matters(desk.c)}


def _libelle(m):
    from .common import matter_display
    return matter_display(m) if m else ''


def _masques(desk, a):
    from .acces5697 import masques
    return masques(desk, a)


def _dossier_visible(desk, a, mid):
    mid = str(mid or '')
    if not IDENT.fullmatch(mid):
        raise Stop('dossier_introuvable')
    if mid in _masques(desk, a) or mid not in _matters(desk):
        raise Stop('dossier_introuvable')
    return mid


def _lien_dossier(mid, vue=''):
    return '/dossier?' + urlencode({'id': mid, **({'vue': vue} if vue else {})})


def _source(kind, ident, libelle, lien=''):
    return {'type': kind, 'id': str(ident or ''), 'libelle': str(libelle or '')[:200], 'lien': lien}


# ------------------------------------------------------------------------------------------------ 1. affaires de la période
def affaires(desk, acteur, debut, fin, marge=MARGE_DEFAUT, dossiers=None):
    """Affaires nécessitant une intervention entre ``debut`` et ``fin`` + ``marge`` jours, dossiers visibles de l'acteur, sans IA.

    Rend ``{'debut', 'fin', 'jusqua', 'items': [...], 'dossiers': [{id, libelle, nombre, a_verifier}], 'sources': {source: état}}`` ;
    chaque item : ``{type, type_libelle, date, quand, titre, dossier, statut, statut_libelle, source}``."""
    from .acces5697 import dossiers_autorises
    a = acteur_de(acteur)
    debut, fin = _date(debut), _date(fin)
    marge = int(marge)
    jusqua = fin + timedelta(days=marge)
    fuseau = fuseau_de(desk, a.compte)
    t0, t1 = _bornes_utc(debut, jusqua, fuseau)
    perimetre = dossiers_autorises(desk, a)
    matters = _matters(desk)
    garde = set(dossiers) if dossiers is not None else None
    sources, items = {}, []

    def admis(mid):
        mid = str(mid or '')
        return mid and mid in matters and mid in perimetre and (garde is None or mid in garde)

    def ajouter(kind, quand, titre, mid, statut, source):
        if not admis(mid):
            return
        items.append({'type': kind, 'type_libelle': TYPES[kind], 'date': str(quand)[:10] if ISO_DATE.match(str(quand)[:10]) else '',
                      'quand': _local(quand, fuseau) if quand else '', 'titre': str(titre or '')[:300], 'dossier': mid,
                      'dossier_libelle': _libelle(matters.get(mid)), 'statut': statut, 'statut_libelle': STATUTS[statut], 'source': source})

    def lire(nom, fn):
        try:
            fn()
            sources[nom] = 'lu'
        except Exception:   # noqa: BLE001 — une source illisible est dite telle, jamais présentée comme vide
            import logging
            logging.getLogger(__name__).exception('situation56120 : source %s', nom)
            sources[nom] = 'illisible'

    def echeances():
        from . import echeances450
        echeances450.ensure_schema(desk)
        for r in _rows(desk, "SELECT id,matter,rule_id,due,status,origin,source_path FROM deadlines450 WHERE due<>'' AND due>=? AND due<=? "
                             "AND status NOT IN ('terminee','annulee') ORDER BY due", (debut.isoformat(), jusqua.isoformat())):
            confirmee = r['status'] in echeances450.INSCRITES
            libelle = '%s — %s' % (echeances450.STATUS_LABELS.get(r['status'], r['status']), str(r['rule_id']).replace('_', ' '))
            ajouter('echeance', r['due'], libelle, r['matter'], 'confirmee' if confirmee else 'a_verifier',
                    _source('echeance', r['id'], 'Échéance du suivi de procédure (%s)' % echeances450.STATUS_LABELS.get(r['status'], r['status']),
                            '/echeances?' + urlencode({'dossier': r['matter']})))

    deja_vus = set()

    def audiences():
        for r in _rows(desk, "SELECT id,event_id,matter,juridiction,type_audience,title,starts,statut,origine FROM audiences5688 "
                             "WHERE starts>=? AND starts<? AND statut NOT IN ('annulee','tenue','renvoyee_sans_date') ORDER BY starts",
                       (t0.isoformat(), t1.isoformat())):
            if r['event_id']:
                deja_vus.add(r['event_id'])
            proposee = str(r['origine'] or '') in ('ia', 'proposition', 'detection', 'modele')
            titre = r['title'] or ('Audience %s' % (r['juridiction'] or '')).strip()
            ajouter('audience', r['starts'], titre, r['matter'], 'a_verifier' if proposee else 'confirmee',
                    _source('audience', r['id'], 'Audience inscrite (%s)' % (r['juridiction'] or 'juridiction à préciser'), _lien_dossier(r['matter'], 'agenda')))

    def agenda():
        for r in _rows(desk, "SELECT id,kind,title,starts,matter,source FROM agenda5634 WHERE status='actif' AND matter<>'' AND starts>=? AND starts<? ORDER BY starts",
                       (t0.isoformat(), t1.isoformat())):
            if r['id'] in deja_vus:
                continue
            kind = 'audience' if r['kind'] == 'audience' else 'rendez_vous'
            ajouter(kind, r['starts'], r['title'], r['matter'], 'confirmee', _source('agenda', r['id'], 'Événement de l’agenda', _lien_dossier(r['matter'], 'agenda')))

    def taches():
        for r in _rows(desk, "SELECT t.id,t.matter,t.title,t.due,COALESCE(x.etat,'a_faire') AS etat,COALESCE(x.responsable,'') AS responsable FROM tasks t "
                             "LEFT JOIN taches5688 x ON x.task_id=t.id WHERE t.status='open' AND (COALESCE(t.due,'')='' OR t.due<=?) ORDER BY "
                             "CASE WHEN COALESCE(t.due,'')='' THEN 1 ELSE 0 END, t.due LIMIT 400", (jusqua.isoformat(),)):
            titre = r['title'] + ((' — responsable : %s' % r['responsable']) if r['responsable'] else '')
            if r['due'] and str(r['due'])[:10] < debut.isoformat():
                titre += ' (en retard)'
            ajouter('tache', r['due'] or '', titre, r['matter'], 'en_cours', _source('tache', r['id'], 'Tâche ouverte', '/taches'))

    def engagements():
        for r in _rows(desk, "SELECT id,matter,expected,quote,due,state FROM commitments_v568 WHERE state NOT IN ('satisfied','cancelled') "
                             "AND due<>'' AND due<=? ORDER BY due LIMIT 200", (jusqua.isoformat(),)):
            confirme = r['state'] in ('confirmed', 'ready')
            ajouter('engagement', r['due'], r['expected'] or r['quote'], r['matter'], 'confirmee' if confirme else 'a_verifier',
                    _source('engagement', r['id'], 'Engagement relevé dans un courriel%s' % ('' if confirme else ' (détecté, non confirmé)'),
                            _lien_dossier(r['matter'], 'echanges')))

    def relances():
        for r in _rows(desk, "SELECT id,dossier,objet,echeance FROM relance56115 WHERE etat='programmee' AND echeance>=? AND echeance<? ORDER BY echeance",
                       (t0.timestamp(), t1.timestamp())):
            quand = datetime.fromtimestamp(float(r['echeance']), timezone.utc).isoformat()
            ajouter('relance', quand, 'Relance si pas de réponse : %s' % (r['objet'] or 'sans objet'), r['dossier'], 'prevue',
                    _source('relance', r['id'], 'Relance programmée', _lien_dossier(r['dossier'], 'echanges')))

    def envois():
        for r in _rows(desk, "SELECT id,matter,depart,apercu,etat FROM envoi_file56106 WHERE etat IN ('en_attente','retenu','suspendu') AND depart>=? AND depart<? "
                             "ORDER BY depart", (t0.timestamp(), t1.timestamp())):
            apercu = _json(r['apercu'], {})
            quand = datetime.fromtimestamp(float(r['depart']), timezone.utc).isoformat()
            ajouter('envoi_differe', quand, 'Envoi différé : %s' % (apercu.get('objet') or apercu.get('subject') or 'courriel'), r['matter'], 'prevue',
                    _source('envoi', r['id'], 'File d’envoi (départ programmé)', _lien_dossier(r['matter'], 'echanges')))

    for nom, fn in (('echeances', echeances), ('audiences', audiences), ('agenda', agenda), ('taches', taches), ('engagements', engagements),
                    ('relances', relances), ('envois', envois)):
        lire(nom, fn)
    items.sort(key=lambda x: (x['date'] or '9999', x['quand'] or '', x['dossier']))
    par = {}
    for x in items:
        d = par.setdefault(x['dossier'], {'id': x['dossier'], 'libelle': x['dossier_libelle'], 'nombre': 0, 'a_verifier': 0})
        d['nombre'] += 1
        d['a_verifier'] += x['statut'] == 'a_verifier'
    return {'debut': debut.isoformat(), 'fin': fin.isoformat(), 'marge': marge, 'jusqua': jusqua.isoformat(), 'fuseau': fuseau, 'items': items,
            'dossiers': sorted(par.values(), key=lambda d: d['libelle'].lower()), 'sources': sources}


# ------------------------------------------------------------------------------------------------ situation du cabinet / du dossier (usage quotidien)
def situation(desk, acteur, dossier='', horizon=HORIZON_DEFAUT):
    """Les quatre rubriques (dossiers nécessitant une intervention, prochaines échéances, engagements envers les clients, travaux prêts), du jour
    à ``horizon`` jours, pour tout le périmètre de l'acteur ou un seul dossier ; sans IA. Chaque élément porte sa source."""
    a = acteur_de(acteur)
    try:
        horizon = int(horizon)
    except (TypeError, ValueError):
        raise Stop('horizon_invalide') from None
    if not 1 <= horizon <= HORIZON_MAX:
        raise Stop('horizon_invalide')
    garde = [_dossier_visible(desk, a, dossier)] if dossier else None
    aujourd = jour(fuseau_de(desk, a.compte))
    per = affaires(desk, a, aujourd.isoformat(), (aujourd + timedelta(days=horizon)).isoformat(), 0, dossiers=garde)
    echeances = [x for x in per['items'] if x['type'] in ('echeance', 'audience')]
    engagements = [x for x in per['items'] if x['type'] == 'engagement']
    from .acces5697 import dossiers_autorises
    perimetre = dossiers_autorises(desk, a)
    matters = _matters(desk)
    travaux = []
    clause, params = perimetre.sql('matter_id')
    for r in _rows(desk, "SELECT id,title,matter_id,created,review_state,production_state FROM prepared_items5689 WHERE lifecycle='current' AND review_state='to_review' "
                         "AND production_state IN ('verified','published') AND matter_id<>'' AND " + clause + (' AND matter_id=?' if garde else '') +
                         ' ORDER BY created DESC LIMIT 40', tuple(params) + (tuple(garde) if garde else ())):
        if r['matter_id'] not in matters:
            continue
        travaux.append({'type': 'travail', 'type_libelle': 'Travail prêt à relire', 'date': str(r['created'])[:10], 'quand': _local(r['created'], per['fuseau']),
                        'titre': r['title'], 'dossier': r['matter_id'], 'dossier_libelle': _libelle(matters.get(r['matter_id'])), 'statut': 'prevue',
                        'statut_libelle': 'Prêt', 'source': _source('livrable', r['id'], 'Document préparé, à relire', '/a-relire')})
    par = {}
    for x in per['items']:
        motif = None
        if x['statut'] == 'a_verifier':
            motif = 'date ou engagement à vérifier'
        elif x['type'] == 'audience':
            motif = 'audience'
        elif x['type'] == 'echeance' and x['date'] and x['date'] <= (aujourd + timedelta(days=7)).isoformat():
            motif = 'échéance dans les 7 jours'
        elif x['type'] == 'tache' and (x['titre'].endswith('(en retard)') or (x['date'] and x['date'] <= aujourd.isoformat())):
            motif = 'tâche en retard ou du jour'
        if motif:
            d = par.setdefault(x['dossier'], {'id': x['dossier'], 'libelle': x['dossier_libelle'], 'motifs': [], 'premier': x['date'] or '9999',
                                              'lien': _lien_dossier(x['dossier']), 'source': _source('fiche', x['dossier'], 'Fiche du dossier', _lien_dossier(x['dossier']))})
            if motif not in d['motifs']:
                d['motifs'].append(motif)
            d['premier'] = min(d['premier'], x['date'] or '9999')
    intervention = sorted(par.values(), key=lambda d: (d['premier'], d['libelle'].lower()))
    rubriques = {'intervention': intervention, 'echeances': echeances, 'engagements': engagements, 'travaux': travaux}
    return {'dossier': garde[0] if garde else '', 'horizon': horizon, 'du': aujourd.isoformat(), 'au': (aujourd + timedelta(days=horizon)).isoformat(),
            'rubriques': [{'cle': k, 'titre': t, 'elements': rubriques[k], 'nombre': len(rubriques[k])} for k, t in RUBRIQUES],
            'a_verifier': sum(1 for x in per['items'] if x['statut'] == 'a_verifier'), 'sources': per['sources'], 'sans_ia': True, 'genere_le': _iso()}


# ------------------------------------------------------------------------------------------------ 2. fiche de reprise
def fiche(desk, acteur, mid, absence_id=''):
    """Fiche de reprise d'un dossier, construite par le code (aucun modèle) ; chaque ligne porte sa source."""
    from . import modele5651
    a = acteur_de(acteur)
    mid = _dossier_visible(desk, a, mid)
    m = _matters(desk)[mid]
    fuseau = fuseau_de(desk, a.compte)
    aujourd = jour(fuseau)
    try:
        modele5651.ensure_schema(desk)
    except Exception:   # noqa: BLE001 — la fiche reste construite à partir des autres sources
        pass
    fiche_src = _source('fiche', mid, 'Fiche du dossier', _lien_dossier(mid))
    sections = {k: [] for k in ('situation', 'role', 'decisions', 'prochaine', 'contacts', 'incertains', 'periode')}

    def ligne(section, texte, source, statut=''):
        sections[section].append({'texte': str(texte)[:600], 'source': source, **({'statut': statut, 'statut_libelle': STATUTS.get(statut, statut)} if statut else {})})

    # situation actuelle
    ligne('situation', 'Dossier %s — client : %s' % (_libelle(m), m.get('client_name') or 'non renseigné'), fiche_src)
    refs = [r for r in (m.get('references') or []) if r and r != mid]
    if refs:
        ligne('situation', 'Références : %s' % ', '.join(refs[:6]), fiche_src)
    for r in _rows(desk, "SELECT etat FROM dossiers_etat5697 WHERE matter=?", (mid,)):
        ligne('situation', 'État du dossier : %s' % str(r['etat']).replace('_', ' '), _source('dossier', mid, 'État du dossier (gestion)', _lien_dossier(mid, 'gestion')))
    for r in _rows(desk, "SELECT id,juridiction,chambre,rg,nature,stade,review FROM d51_procedures WHERE matter=? AND statut='active' ORDER BY reference DESC, updated DESC LIMIT 3", (mid,)):
        txt = 'Procédure : %s' % ' · '.join(x for x in (r['juridiction'], r['chambre'], ('RG ' + r['rg']) if r['rg'] else '', r['nature'], r['stade']) if x)
        src = _source('procedure', r['id'], 'Procédure relevée dans la fiche', _lien_dossier(mid, 'juridiction'))
        if r['review'] == 'propose':
            ligne('incertains', txt + ' — proposée, non vérifiée', src, 'a_verifier')
        else:
            ligne('situation', txt, src)
    from .fiche460 import doc_href
    derniers = _rows(desk, "SELECT path,name,nature,doc_date,modified FROM d51_documents WHERE matter=? ORDER BY COALESCE(NULLIF(doc_date,''),modified) DESC LIMIT 3", (mid,))
    for d in derniers:
        ligne('situation', 'Document récent : %s (%s%s)' % (d['name'], modele5651.NATURES.get(d['nature'], d['nature']), (', ' + d['doc_date']) if d['doc_date'] else ''),
              _source('document', d['path'], d['name'], doc_href(d['path'], mid)))
    for c in _rows(desk, "SELECT id,mail_key,sender,mail_date FROM portfolio_mail_links WHERE matter=? AND status IN ('confirmed','certain','classe','auto') "
                         "ORDER BY mail_date DESC LIMIT 2", (mid,)):
        ligne('situation', 'Dernier courriel classé : %s, de %s' % (_local(c['mail_date'], fuseau), c['sender'] or 'expéditeur inconnu'),
              _source('courriel', c['mail_key'], 'Courriel classé au dossier', _lien_dossier(mid, 'echanges')))
    # rôle du cabinet
    clients = _rows(desk, "SELECT p.id,p.display_name,COALESCE(pa.role,'') AS role FROM d51_parties p LEFT JOIN d51_participations pa ON pa.party_id=p.id "
                          "WHERE p.matter=? AND p.status='active' AND p.client=1 LIMIT 4", (mid,))
    for p in clients:
        ligne('role', 'Le cabinet assiste %s%s' % (p['display_name'], (' (%s)' % p['role']) if p['role'] else ''),
              _source('partie', p['id'], 'Partie cliente de la fiche', _lien_dossier(mid, 'parties')))
    if not clients:
        ligne('role', 'Client du registre : %s' % (m.get('client_name') or 'non renseigné'), fiche_src)
        ligne('incertains', 'Rôle du cabinet (demandeur, défendeur, conseil) non renseigné dans la fiche', _source('fiche', mid, 'Parties du dossier', _lien_dossier(mid, 'parties')), 'a_verifier')
    # décisions déjà prises
    for r in _rows(desk, "SELECT id,kind,subject,text,author,created FROM d51_cabinet_decisions WHERE matter=? AND status='active' ORDER BY created DESC LIMIT 12", (mid,)):
        from .memoire5651 import DECISION_KINDS
        ligne('decisions', '%s : %s' % (DECISION_KINDS.get(r['kind'], r['kind']), r['text']),
              _source('decision_cabinet', r['id'], 'Décision du cabinet (%s, %s)' % (r['author'], str(r['created'])[:10]), _lien_dossier(mid, 'faits')))
    for d in _rows(desk, "SELECT path,name,nature,doc_date FROM d51_documents WHERE matter=? AND nature IN ('jugement','ordonnance','arret') "
                         "ORDER BY COALESCE(NULLIF(doc_date,''),modified) DESC LIMIT 4", (mid,)):
        ligne('decisions', '%s : %s%s' % (modele5651.NATURES.get(d['nature'], d['nature']), d['name'], (' du ' + d['doc_date']) if d['doc_date'] else ''),
              _source('document', d['path'], d['name'], doc_href(d['path'], mid)))
    # prochaine action
    t = _rows(desk, "SELECT id,title,due FROM tasks WHERE matter=? AND status='open' ORDER BY CASE WHEN COALESCE(due,'')='' THEN 1 ELSE 0 END, due LIMIT 1", (mid,))
    e = _rows(desk, "SELECT id,rule_id,due,status FROM deadlines450 WHERE matter=? AND due>=? AND status NOT IN ('terminee','annulee') ORDER BY due LIMIT 1",
              (mid, aujourd.isoformat()))
    if t:
        ligne('prochaine', '%s%s' % (t[0]['title'], (' — avant le %s' % t[0]['due']) if t[0]['due'] else ' — sans date'), _source('tache', t[0]['id'], 'Tâche ouverte', '/taches'), 'en_cours')
    if e:
        from .echeances450 import INSCRITES, STATUS_LABELS
        ok = e[0]['status'] in INSCRITES
        ligne('prochaine', 'Échéance du %s (%s)' % (e[0]['due'], str(e[0]['rule_id']).replace('_', ' ')),
              _source('echeance', e[0]['id'], 'Échéance (%s)' % STATUS_LABELS.get(e[0]['status'], e[0]['status']), '/echeances?dossier=' + mid),
              'confirmee' if ok else 'a_verifier')
    if not t and not e:
        ligne('prochaine', 'Aucune prochaine action inscrite (ni tâche ouverte, ni échéance à venir)', fiche_src, 'a_verifier')
    # personnes à contacter
    roles = {'client': 'Client', 'confrere_adverse': 'Confrère adverse', 'juridiction': 'Juridiction', 'expert': 'Expert', 'commissaire_justice': 'Commissaire de justice',
             'tiers': 'Tiers', 'administration': 'Administration', 'autre_partie': 'Autre partie', 'prospect': 'Prospect', 'personnel': 'Personnel'}
    for c in (m.get('correspondents') or [])[:12]:
        ligne('contacts', '%s : %s%s' % (roles.get(c.get('role'), c.get('role') or 'Contact'), c.get('name') or c.get('email') or '',
                                         (' <%s>' % c['email']) if c.get('email') and c.get('name') else ''), fiche_src)
    for p in _rows(desk, "SELECT id,display_name,counsel FROM d51_parties WHERE matter=? AND status='active' AND client=0 AND counsel<>'' LIMIT 6", (mid,)):
        ligne('contacts', 'Conseil de %s : %s' % (p['display_name'], p['counsel']), _source('partie', p['id'], 'Partie adverse (fiche)', _lien_dossier(mid, 'parties')))
    for r in _rows(desk, "SELECT id,juridiction,chambre,rg FROM d51_procedures WHERE matter=? AND statut='active' AND juridiction<>'' LIMIT 2", (mid,)):
        ligne('contacts', 'Juridiction : %s%s' % (r['juridiction'], (' — RG ' + r['rg']) if r['rg'] else ''), _source('procedure', r['id'], 'Procédure (fiche)', _lien_dossier(mid, 'juridiction')))
    if not sections['contacts']:
        ligne('incertains', 'Aucune personne à contacter inscrite dans la fiche', fiche_src, 'a_verifier')
    # points incertains
    from .echeances450 import STATUS_LABELS as ST
    for r in _rows(desk, "SELECT id,due,rule_id,status FROM deadlines450 WHERE matter=? AND status IN ('a_confirmer','a_completer') ORDER BY due LIMIT 10", (mid,)):
        ligne('incertains', 'Échéance %s du %s (%s) : à vérifier, jamais confirmée' % (str(r['rule_id']).replace('_', ' '), r['due'] or 'date inconnue', ST.get(r['status'], r['status'])),
              _source('echeance', r['id'], 'Échéance proposée', '/echeances?dossier=' + mid), 'a_verifier')
    for g in _rows(desk, "SELECT id,expected FROM d51_gaps WHERE matter=? AND state='ouverte' AND kind<>'fichier_illisible' ORDER BY created LIMIT 8", (mid,)):
        ligne('incertains', 'Information manquante : %s' % g['expected'], _source('lacune', g['id'], 'Information à fournir', _lien_dossier(mid, 'travail')), 'a_verifier')
    for c in _rows(desk, "SELECT id,expected,quote,due FROM commitments_v568 WHERE matter=? AND state='detected' LIMIT 6", (mid,)):
        ligne('incertains', 'Engagement détecté, non confirmé : %s%s' % (c['expected'] or c['quote'], (' (échéance %s)' % c['due']) if c['due'] else ''),
              _source('engagement', c['id'], 'Engagement relevé dans un courriel', _lien_dossier(mid, 'echanges')), 'a_verifier')
    illisibles = _rows(desk, "SELECT COUNT(*) AS n FROM d51_documents WHERE matter=? AND reading IN ('erreur','protegee','non_prise_en_charge','illisible')", (mid,))
    if illisibles and illisibles[0]['n']:
        ligne('incertains', '%d document(s) illisible(s) non lus par le logiciel' % illisibles[0]['n'], _source('documents', mid, 'Documents illisibles', _lien_dossier(mid, 'fichiers')), 'a_verifier')
    # période de l'absence
    absence = None
    if absence_id:
        absence = _absence_brute(desk, absence_id)
    if absence:
        try:
            per = affaires(desk, a, absence['debut'], absence['fin'], absence['marge'], dossiers=[mid])
            for x in per['items']:
                sections['periode'].append({'texte': '%s — %s : %s' % (x['quand'] or 'sans date', x['type_libelle'], x['titre']), 'source': x['source'],
                                            'statut': x['statut'], 'statut_libelle': x['statut_libelle']})
        except Stop:
            pass
    titres = (('situation', 'Situation actuelle'), ('role', 'Rôle du cabinet'), ('decisions', 'Décisions déjà prises'), ('prochaine', 'Prochaine action'),
              ('contacts', 'Personnes à contacter'), ('incertains', 'Points incertains'), ('periode', 'Pendant l’absence'))
    resume = None
    if absence:
        r = _rows(desk, 'SELECT resume_ia,resume_ia_le,resume_ia_modele FROM situation56120_dossiers WHERE absence=? AND dossier=?', (absence['id'], mid))
        if r and r[0]['resume_ia']:
            resume = {'texte': r[0]['resume_ia'], 'le': r[0]['resume_ia_le'], 'modele': r[0]['resume_ia_modele'],
                      'mention': 'Résumé rédigé par l’IA à partir de cette fiche : à vérifier ; il n’ajoute aucune date ni aucun fait.'}
    return {'dossier': {'id': mid, 'libelle': _libelle(m), 'client': m.get('client_name') or ''}, 'genere_le': _iso(), 'sans_ia': True,
            'construite_par': 'Construite par le logiciel à partir de la fiche, de l’agenda, des tâches et des documents (sans IA).',
            'sections': [{'cle': k, 'titre': t, 'lignes': sections[k]} for k, t in titres if sections[k] or k in ('prochaine', 'incertains')],
            'resume_ia': resume, 'absence': absence['id'] if absence else ''}


# ------------------------------------------------------------------------------------------------ 3. documents exacts
def documents(desk, acteur, mid):
    """Documents exacts à transmettre pour un dossier, ordonnés par catégorie puis date ; version remise quand elle existe."""
    from .fiche460 import doc_href
    a = acteur_de(acteur)
    mid = _dossier_visible(desk, a, mid)
    out, vus = [], set()

    def ajouter(cat, titre, chemin, quand, empreinte, source, remise=False, note=''):
        if not chemin or (cat, chemin) in vus:
            return
        vus.add((cat, chemin))
        out.append({'categorie': cat, 'categorie_libelle': dict(CATEGORIES_DOCUMENTS)[cat], 'titre': str(titre or Path(chemin).name)[:200], 'chemin': chemin,
                    'date': str(quand or '')[:10], 'empreinte': str(empreinte or ''), 'version_remise': bool(remise), 'note': note,
                    'lien': doc_href(chemin, mid), 'source': source})

    remises = _rows(desk, "SELECT id,fichiers,etat,created FROM remises5697 WHERE matter=? AND etat IN ('transmise','acces_constate','copie_prete','partage_actif','partage_a_verifier') "
                          "ORDER BY created DESC LIMIT 10", (mid,))
    conclusions_remises = False
    for r in remises:
        for f in _json(r['fichiers'], []):
            if not isinstance(f, dict):
                continue
            chemin = f.get('copie') or f.get('path') or f.get('chemin') or ''
            nom = f.get('nom') or f.get('name') or Path(str(chemin)).name
            cat = 'conclusions' if 'conclusion' in str(nom).lower() else 'piece'
            conclusions_remises |= cat == 'conclusions'
            ajouter(cat, nom, chemin, r['created'], f.get('sha256') or f.get('empreinte') or '',
                    _source('remise', r['id'], 'Version remise (%s)' % str(r['etat']).replace('_', ' '), _lien_dossier(mid, 'gestion')), remise=True)
    natures = {'conclusions': 'conclusions', 'jugement': 'decision', 'ordonnance': 'decision', 'arret': 'decision', 'rpva': 'accuse', 'signification': 'accuse',
               'bordereau': 'piece'}
    docs = _rows(desk, "SELECT path,name,nature,doc_date,modified,text_sha,usage_piece FROM d51_documents WHERE matter=? ORDER BY COALESCE(NULLIF(doc_date,''),modified) DESC LIMIT 400", (mid,))
    nb = {}
    for d in docs:
        cat = natures.get(d['nature'])
        if cat is None and str(d['usage_piece']) in ('oui', 'piece', 'produite'):
            cat = 'piece'
        if cat is None:
            continue
        limite = {'conclusions': 1 if conclusions_remises else 2, 'decision': 3, 'accuse': 4, 'piece': 15}[cat]
        if nb.get(cat, 0) >= limite:
            continue
        nb[cat] = nb.get(cat, 0) + 1
        note = 'Version la plus récente du dossier : remise non attestée.' if cat == 'conclusions' and not conclusions_remises else ''
        ajouter(cat, d['name'], d['path'], d['doc_date'] or d['modified'], '', _source('document', d['path'], 'Document classé (%s)' % d['nature'], doc_href(d['path'], mid)), note=note)
    for r in _rows(desk, "SELECT id,path,created FROM deadline_actes5696 WHERE matter=? AND type_acte='ordonnance_calendrier' ORDER BY created DESC LIMIT 2", (mid,)):
        ajouter('calendrier', Path(r['path']).name, r['path'], r['created'], '', _source('acte', r['id'], 'Calendrier relevé par le suivi des échéances', doc_href(r['path'], mid)))
    for r in _rows(desk, "SELECT id,title,path,sha256,created,review_state FROM prepared_items5689 WHERE matter_id=? AND lifecycle='current' AND path<>'' "
                         "AND review_state IN ('to_review','changes_requested') ORDER BY created DESC LIMIT 10", (mid,)):
        ajouter('brouillon', r['title'], r['path'], r['created'], r['sha256'], _source('livrable', r['id'], 'Document préparé, à relire', '/a-relire'))
    ordre = [c for c, _ in CATEGORIES_DOCUMENTS]
    out.sort(key=lambda x: (ordre.index(x['categorie']), '' if x['version_remise'] else '1', -int(x['date'].replace('-', '') or 0)))
    for i, x in enumerate(out, 1):
        x['rang'] = i
    return {'dossier': mid, 'documents': out, 'genere_le': _iso()}


def dossier_zip(desk, acteur, mid, absence_id='', lecteur=None):
    """Dossier de reprise en ZIP : sommaire (HTML et texte), fiche de reprise, documents lisibles, empreintes SHA-256 (``SHA256SUMS``).
    ``lecteur(chemin, limite) -> bytes`` : lecture des octets (essais) ; par défaut, le stockage du cabinet. Un document illisible est dit tel."""
    import io
    import zipfile
    from html import escape
    a = acteur_de(acteur)
    f = fiche(desk, a, mid, absence_id)
    docs = documents(desk, a, mid)['documents']
    if lecteur is None:
        from .office440 import dav_client
        client = dav_client(desk)
        lecteur = client.read_archive
    tampon, total, empreintes, lignes = io.BytesIO(), 0, [], []
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        for d in docs:
            nom = '%02d-%s' % (d['rang'], re.sub(r'[^A-Za-z0-9._ -]', '_', Path(d['chemin']).name)[:90] or 'document')
            etat, sha = 'inclus', ''
            try:
                if total >= MAX_ZIP_TOTAL:
                    raise Stop('taille')
                brut = lecteur(d['chemin'], MAX_ZIP_FICHIER)
                if not isinstance(brut, (bytes, bytearray)):
                    raise Stop('illisible')
                sha = hashlib.sha256(brut).hexdigest()
                if d['empreinte'] and d['empreinte'] != sha:
                    etat = 'inclus — empreinte différente de celle enregistrée (fichier modifié depuis)'
                total += len(brut)
                z.writestr('documents/' + nom, bytes(brut))
                empreintes.append('%s  documents/%s' % (sha, nom))
            except Exception:   # noqa: BLE001 — un document non lu est dit tel dans le sommaire, jamais omis en silence
                etat = 'non inclus : à ouvrir dans l’application (lecture impossible ou trop volumineux)'
            lignes.append((d, nom, etat, sha))
        texte = ['DOSSIER DE REPRISE — %s' % f['dossier']['libelle'], 'Généré le %s par le logiciel (sans IA).' % f['genere_le'], '']
        for s in f['sections']:
            texte.append(s['titre'].upper())
            texte += ['- %s%s [source : %s]' % (l['texte'], (' (%s)' % l['statut_libelle']) if l.get('statut') else '', l['source']['libelle']) for l in s['lignes']]
            texte.append('')
        texte.append('DOCUMENTS (ordre de lecture)')
        for d, nom, etat, sha in lignes:
            texte.append('%d. [%s] %s — %s%s — %s%s' % (d['rang'], d['categorie_libelle'], d['titre'], d['date'] or 'sans date',
                                                       ' — version remise' if d['version_remise'] else '', etat, (' — SHA-256 ' + sha) if sha else ''))
        if f.get('resume_ia'):
            texte += ['', 'RÉSUMÉ RÉDIGÉ PAR L’IA (à vérifier) :', f['resume_ia']['texte']]
        z.writestr('sommaire.txt', '\n'.join(texte) + '\n')
        html = ['<!doctype html><html lang="fr"><meta charset="utf-8"><title>Dossier de reprise</title><h1>Dossier de reprise — %s</h1><p>%s</p>' % (
            escape(f['dossier']['libelle']), escape(f['construite_par']))]
        for s in f['sections']:
            html.append('<h2>%s</h2><ul>%s</ul>' % (escape(s['titre']), ''.join('<li>%s%s <small>(source : %s)</small></li>' % (
                escape(l['texte']), (' <strong>%s</strong>' % escape(l['statut_libelle'])) if l.get('statut') else '', escape(l['source']['libelle'])) for l in s['lignes'])))
        html.append('<h2>Documents</h2><ol>%s</ol>' % ''.join('<li>[%s] %s — %s%s — %s</li>' % (
            escape(d['categorie_libelle']), escape(d['titre']), escape(d['date'] or 'sans date'), ' — version remise' if d['version_remise'] else '', escape(etat))
            for d, nom, etat, sha in lignes))
        if f.get('resume_ia'):
            html.append('<h2>Résumé rédigé par l’IA (à vérifier)</h2><p>%s</p>' % escape(f['resume_ia']['texte']))
        z.writestr('sommaire.html', ''.join(html))
        z.writestr('fiche-de-reprise.json', json.dumps({'fiche': f, 'documents': docs}, ensure_ascii=False, indent=1, default=str))
        z.writestr('SHA256SUMS', '\n'.join(empreintes) + ('\n' if empreintes else ''))
    brut = tampon.getvalue()
    return {'nom': 'reprise-%s-%s.zip' % (mid, jour(fuseau_de(desk, a.compte)).isoformat()), 'octets': brut, 'sha256': hashlib.sha256(brut).hexdigest(),
            'inclus': sum(1 for x in lignes if x[2].startswith('inclus')), 'documents': len(lignes)}


# ------------------------------------------------------------------------------------------------ absences
def _absence_brute(desk, ident):
    if not pret(desk):
        return None
    rows = _rows(desk, 'SELECT * FROM situation56120_relais WHERE id=?', (str(ident or ''),))
    if not rows:
        return None
    r = rows[0]
    r['dossiers'] = _json(r['dossiers'], [])
    return r


def _absence(desk, a, ident, ecriture=False):
    r = _absence_brute(desk, ident)
    if not r or (r['titulaire'] != a.compte and a.role != 'administrateur'):
        raise Stop('absence_introuvable')
    if ecriture and r['etat'] == 'terminee':
        raise Stop('absence_close')
    return r


def _cle(data):
    cle = str(data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('cle_invalide')
    return cle


def preparer(desk, acteur, data):
    """« Organiser un relais » (``nature='relais'``) ou « Transmettre un dossier à un confrère » (``nature='transmission'``, un seul dossier,
    ``mode`` limitée ou définitive) : crée (ou met à jour, révision attendue) le relais de l'acteur ; rend le relais et les affaires de la période."""
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    ensure_schema(desk)
    nature = str(data.get('nature') or 'relais')
    if nature not in NATURES:
        raise Stop('nature_invalide')
    mode = str(data.get('mode') or '') if nature == 'transmission' else ''
    if nature == 'transmission' and mode not in MODES_TRANSMISSION:
        raise Stop('mode_invalide')
    seul = _dossier_visible(desk, a, data.get('dossier')) if nature == 'transmission' else ''
    debut, fin = _date(data.get('debut')), _date(data.get('fin'))
    try:
        marge = int(data.get('marge', MARGE_DEFAUT))
    except (TypeError, ValueError):
        raise Stop('marge_invalide') from None
    if not 0 <= marge <= MARGE_MAX:
        raise Stop('marge_invalide')
    if fin < debut or (fin - debut).days > (DUREE_MAX_TRANSMISSION if mode == 'definitive' else DUREE_MAX_JOURS):
        raise Stop('periode_invalide')
    fuseau = fuseau_de(desk, a.compte)
    if fin < jour(fuseau):
        raise Stop('periode_passee')
    stamp = _iso()
    ident = str(data.get('absence') or '')
    cle = _cle(data)
    if ident:
        r = _absence(desk, a, ident, ecriture=True)
        if int(data.get('revision') or 0) != r['revision']:
            raise Stop('version_perimee')
        desk.db.execute('UPDATE situation56120_relais SET debut=?,fin=?,marge=?,revision=revision+1,maj_le=? WHERE id=? AND revision=?',
                        (debut.isoformat(), fin.isoformat(), marge, stamp, ident, r['revision']))
    else:
        deja = _rows(desk, 'SELECT id,debut,fin,marge,nature,mode,dossiers FROM situation56120_relais WHERE titulaire=? AND cle=?', (a.compte, cle))
        if deja:
            if (deja[0]['debut'], deja[0]['fin'], deja[0]['marge'], deja[0]['nature'], deja[0]['mode']) != (debut.isoformat(), fin.isoformat(), marge, nature, mode) \
                    or (seul and _json(deja[0]['dossiers'], []) != [seul]):
                raise Stop('cle_deja_utilisee')
            ident = deja[0]['id']
        else:
            ident = ('tra-' if nature == 'transmission' else 'rel-') + uuid.uuid4().hex[:16]
            desk.db.execute('INSERT INTO situation56120_relais(id,titulaire,role,debut,fin,marge,fuseau,etat,dossiers,cle,revision,cree_le,maj_le,nature,mode) '
                            "VALUES(?,?,?,?,?,?,?,'preparee',?,?,1,?,?,?,?)", (ident, a.compte, a.role, debut.isoformat(), fin.isoformat(), marge, fuseau,
                                                                              json.dumps([seul] if seul else []), cle, stamp, stamp, nature, mode))
            if seul:
                desk.db.execute('INSERT OR IGNORE INTO situation56120_dossiers(absence,dossier) VALUES(?,?)', (ident, seul))
            journaliser(desk, a.compte, 'transmission' if seul else 'absence_preparee', absence=ident, dossier=seul,
                        detail={'debut': debut.isoformat(), 'fin': fin.isoformat(), 'marge': marge, 'nature': nature, 'mode': mode})
    desk.db.commit()
    r = _absence(desk, a, ident)
    per = affaires(desk, a, r['debut'], r['fin'], r['marge'])
    if not r['dossiers']:   # premier calcul : les dossiers qui ont une affaire sur la période sont proposés cochés
        choisir_dossiers(desk, a, {'absence': ident, 'revision': r['revision'], 'dossiers': [d['id'] for d in per['dossiers']]}, vide_permis=True)
        r = _absence(desk, a, ident)
    return {'absence': vue_absence(desk, a, r), 'affaires': per}


def choisir_dossiers(desk, acteur, data, vide_permis=False):
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    r = _absence(desk, a, data.get('absence'), ecriture=True)
    if int(data.get('revision') or 0) != r['revision']:
        raise Stop('version_perimee')
    voulus = data.get('dossiers')
    if not isinstance(voulus, list):
        raise Stop('dossiers_requis')
    garde = []
    for mid in voulus[:300]:
        garde.append(_dossier_visible(desk, a, mid))
    garde = sorted(set(garde))
    if not garde and not vide_permis:
        raise Stop('dossiers_requis')
    desk.db.execute('UPDATE situation56120_relais SET dossiers=?,revision=revision+1,maj_le=? WHERE id=? AND revision=?',
                    (json.dumps(garde), _iso(), r['id'], r['revision']))
    for mid in garde:
        desk.db.execute('INSERT OR IGNORE INTO situation56120_dossiers(absence,dossier) VALUES(?,?)', (r['id'], mid))
    desk.db.commit()
    return vue_absence(desk, a, _absence(desk, a, r['id']))


def client_informe(desk, acteur, data):
    """Case « client informé » d'un dossier de l'absence : rappel non bloquant, décision de l'avocat, consignée."""
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    r = _absence(desk, a, data.get('absence'), ecriture=True)
    mid = _dossier_visible(desk, a, data.get('dossier'))
    if mid not in r['dossiers']:
        raise Stop('dossier_hors_absence')
    oui = data.get('informe') is True
    desk.db.execute('INSERT OR IGNORE INTO situation56120_dossiers(absence,dossier) VALUES(?,?)', (r['id'], mid))
    desk.db.execute('UPDATE situation56120_dossiers SET client_informe=?,client_informe_le=?,client_informe_par=? WHERE absence=? AND dossier=?',
                    (1 if oui else 0, _iso() if oui else '', a.compte if oui else '', r['id'], mid))
    journaliser(desk, a.compte, 'client_informe' if oui else 'client_informe_retire', absence=r['id'], dossier=mid)
    desk.db.commit()
    return vue_absence(desk, a, _absence(desk, a, r['id']))


def vue_absence(desk, a, r):
    infos = {x['dossier']: x for x in _rows(desk, 'SELECT * FROM situation56120_dossiers WHERE absence=?', (r['id'],))}
    matters = _matters(desk)
    masques = _masques(desk, a)
    dossiers = [{'id': mid, 'libelle': _libelle(matters.get(mid)), 'client_informe': bool(infos.get(mid, {}).get('client_informe')),
                 'client_informe_le': infos.get(mid, {}).get('client_informe_le', ''), 'resume_ia': bool(infos.get(mid, {}).get('resume_ia'))}
                for mid in r['dossiers'] if mid in matters and mid not in masques]
    expirer(desk)
    delegs = [vue_delegation(desk, d) for d in _rows(desk, 'SELECT * FROM situation56120_delegations WHERE absence=? ORDER BY cree_le', (r['id'],))]
    return {'id': r['id'], 'titulaire': r['titulaire'], 'debut': r['debut'], 'fin': r['fin'], 'marge': r['marge'], 'etat': r['etat'],
            'nature': r.get('nature') or 'relais', 'nature_libelle': NATURES.get(r.get('nature') or 'relais', ''), 'mode': r.get('mode') or '',
            'mode_libelle': MODES_TRANSMISSION.get(r.get('mode') or '', ''),
            'etat_libelle': ETATS_ABSENCE.get(r['etat'], r['etat']), 'revision': r['revision'], 'dossiers': dossiers, 'delegations': delegs,
            'close_le': r['close_le'], 'en_cours': r['debut'] <= jour(r['fuseau']).isoformat() <= r['fin'],
            'terminee_periode': jour(r['fuseau']).isoformat() > r['fin']}


def absences_de(desk, acteur):
    a = acteur_de(acteur)
    if not pret(desk):
        return []
    return [vue_absence(desk, a, dict(r, dossiers=_json(r['dossiers'], [])))
            for r in _rows(desk, "SELECT * FROM situation56120_relais WHERE titulaire=? ORDER BY CASE etat WHEN 'terminee' THEN 1 ELSE 0 END, debut DESC LIMIT 12", (a.compte,))]


# ------------------------------------------------------------------------------------------------ confrères désignés (Paramètres)
def _peut_regler(desk, a):
    if a.role == 'administrateur':
        return True
    from .membres5650 import effective_rights
    try:
        return a.role == 'avocat' and effective_rights(desk.c['state_dir'], a.compte, a.role).get('reglages') is True and not est_confrere(desk.c['state_dir'], a.compte)
    except Stop:
        return False


def _operations(valeur, permis=OPERATIONS_ORDRE):
    if not isinstance(valeur, list) or any(not isinstance(x, str) for x in valeur):
        raise Stop('operations_invalides')
    ops = set(valeur) | {'consulter'}
    if not ops <= set(OPERATIONS):
        raise Stop('operations_invalides')
    if not ops <= set(permis):
        raise Stop('operation_hors_regle')
    return [o for o in OPERATIONS_ORDRE if o in ops]


def confreres(desk):
    ensure_schema(desk)
    designes = set(_registre(desk.c['state_dir']).get('confreres') or ())
    out = []
    for r in _rows(desk, "SELECT * FROM situation56120_confreres WHERE etat='designe' ORDER BY nom, compte"):
        out.append({'compte': r['compte'], 'nom': r['nom'] or r['compte'], 'operations': _json(r['operations'], ['consulter']), 'designe_le': r['designe_le'],
                    'ordre_professionnel': r.get('ordre_professionnel') or '',
                    'designe_par': r['designe_par'], 'registre': r['compte'] in designes})
    return out


def designer(desk, acteur, data, auth=None):
    """Désigne à l'avance un compte du cabinet comme confrère de suppléance (administrateur ou droit « Réglages »)."""
    from . import membres5650
    a = acteur_de(acteur)
    if not _peut_regler(desk, a):
        raise Stop('reglages_requis')
    ensure_schema(desk)
    compte = str(data.get('compte') or '').strip()
    membres = membres5650.directory(desk, auth or {})
    m = membres.get(compte)
    if not compte or compte == a.compte or compte in ('cabinet', 'pilote', 'agent_cabinet') or not m or m.get('role') not in ('avocat', 'assistant'):
        raise Stop('confrere_invalide')
    ops = _operations(data.get('operations') if data.get('operations') is not None else ['consulter', 'preparer'])
    # habilitation du confrère telle que le cabinet la décrit (ordre professionnel et numéro de membre, de tout pays) : texte libre, aucun format imposé
    ordre = ' '.join(str(data.get('ordre_professionnel') or '').split())[:160]
    stamp = _iso()
    membres5650.set_confrere(desk.c['state_dir'], compte, True)
    desk.db.execute("INSERT INTO situation56120_confreres(compte,nom,operations,etat,designe_par,designe_le,maj_le,ordre_professionnel) VALUES(?,?,?,'designe',?,?,?,?) "
                    "ON CONFLICT(compte) DO UPDATE SET nom=excluded.nom,operations=excluded.operations,etat='designe',designe_par=excluded.designe_par,ordre_professionnel=excluded.ordre_professionnel,"
                    "designe_le=CASE WHEN situation56120_confreres.etat='designe' THEN situation56120_confreres.designe_le ELSE excluded.designe_le END,"
                    "retire_par='',retire_le='',maj_le=excluded.maj_le", (compte, str(m.get('name') or compte)[:120], json.dumps(ops), a.compte, stamp, stamp, ordre))
    journaliser(desk, a.compte, 'confrere_designe', detail={'compte': compte, 'operations': ops, 'ordre_professionnel': ordre})
    desk.db.commit()
    desk.audit('situation56120_confrere_designe', {'compte': compte, 'operations': ops, 'par': a.compte})
    return confreres(desk)


def retirer_confrere(desk, acteur, data):
    """Retire la désignation : toutes les délégations actives de ce compte sont révoquées dans le même geste ; le compte retrouve les droits de son rôle."""
    from . import membres5650
    a = acteur_de(acteur)
    if not _peut_regler(desk, a):
        raise Stop('reglages_requis')
    ensure_schema(desk)
    compte = str(data.get('compte') or '').strip()
    if not _rows(desk, "SELECT 1 FROM situation56120_confreres WHERE compte=? AND etat='designe'", (compte,)):
        raise Stop('confrere_non_designe')
    stamp = _iso()
    for d in _rows(desk, "SELECT id FROM situation56120_delegations WHERE confrere=? AND etat IN ('active','programmee')", (compte,)):
        desk.db.execute("UPDATE situation56120_delegations SET etat='revoquee',revoquee_le=?,revoquee_par=?,motif=?,maj_le=? WHERE id=?",
                        (stamp, a.compte, 'désignation retirée', stamp, d['id']))
        journaliser(desk, a.compte, 'delegation_revoquee', delegation=d['id'], detail={'motif': 'désignation retirée'})
    desk.db.execute("UPDATE situation56120_confreres SET etat='retire',retire_par=?,retire_le=?,maj_le=? WHERE compte=?", (a.compte, stamp, stamp, compte))
    journaliser(desk, a.compte, 'confrere_retire', detail={'compte': compte})
    desk.db.commit()
    membres5650.set_confrere(desk.c['state_dir'], compte, False)
    desk.audit('situation56120_confrere_retire', {'compte': compte, 'par': a.compte})
    return confreres(desk)


# ------------------------------------------------------------------------------------------------ 4. délégation
def deleguer(desk, acteur, data):
    """Délégation limitée : confrère désigné, dossiers choisis (parmi ceux de l'absence et visibles du titulaire), opérations permises par la
    règle du confrère ET par les droits du titulaire, période incluse dans l'absence. Révocable à tout moment, expire à la fin."""
    from . import membres5650
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    r = _absence(desk, a, data.get('absence'), ecriture=True)
    ensure_schema(desk)
    compte = str(data.get('confrere') or '').strip()
    regle = _rows(desk, "SELECT * FROM situation56120_confreres WHERE compte=? AND etat='designe'", (compte,))
    if not regle or not est_confrere(desk.c['state_dir'], compte):
        raise Stop('confrere_non_designe')
    if compte == a.compte:
        raise Stop('confrere_invalide')
    ops = _operations(data.get('operations') if data.get('operations') is not None else ['consulter'], _json(regle[0]['operations'], ['consulter']))
    droits = membres5650.effective_rights(desk.c['state_dir'], a.compte, a.role)
    for op in ops:
        if any(not droits.get(x) for x in DROITS_PAR_OPERATION[op]):
            raise Stop('operation_hors_droits')
    voulus = data.get('dossiers')
    if not isinstance(voulus, list) or not voulus:
        raise Stop('dossiers_requis')
    garde = sorted({_dossier_visible(desk, a, x) for x in voulus[:300]})
    if any(x not in r['dossiers'] for x in garde):
        raise Stop('dossier_hors_absence')
    debut = _date(data.get('debut') or r['debut'])
    fin = _date(data.get('fin') or r['fin'])
    if fin < debut or debut < _date(r['debut']) - timedelta(days=MARGE_MAX) or fin > _date(r['fin']) + timedelta(days=r['marge']):
        raise Stop('periode_invalide')
    if fin < jour(r['fuseau']):
        raise Stop('periode_passee')
    cle = _cle(data)
    deja = _rows(desk, 'SELECT id,confrere,dossiers,operations,debut,fin FROM situation56120_delegations WHERE absence=? AND cle=?', (r['id'], cle))
    if deja:
        x = deja[0]
        if (x['confrere'], _json(x['dossiers'], []), _json(x['operations'], []), x['debut'], x['fin']) != (compte, garde, ops, debut.isoformat(), fin.isoformat()):
            raise Stop('cle_deja_utilisee')
        return vue_absence(desk, a, _absence(desk, a, r['id']))
    ident = 'del-' + uuid.uuid4().hex[:16]
    stamp = _iso()
    desk.db.execute('INSERT INTO situation56120_delegations(id,absence,titulaire,role_titulaire,confrere,dossiers,operations,debut,fin,fuseau,etat,cle,cree_le,cree_par,maj_le) '
                    "VALUES(?,?,?,?,?,?,?,?,?,?,'active',?,?,?,?)", (ident, r['id'], a.compte, a.role, compte, json.dumps(garde), json.dumps(ops),
                                                                      debut.isoformat(), fin.isoformat(), r['fuseau'], cle, stamp, a.compte, stamp))
    journaliser(desk, a.compte, 'delegation_creee', absence=r['id'], delegation=ident, dossier=','.join(garde),
                detail={'confrere': compte, 'operations': ops, 'debut': debut.isoformat(), 'fin': fin.isoformat()})
    desk.db.commit()
    desk.audit('situation56120_delegation', {'id': ident, 'confrere': compte, 'dossiers': garde, 'operations': ops, 'debut': debut.isoformat(), 'fin': fin.isoformat()})
    return vue_absence(desk, a, _absence(desk, a, r['id']))


def revoquer(desk, acteur, data):
    """Révocation immédiate (relue à l'accès suivant du confrère) ; l'historique et le journal restent."""
    a = acteur_de(acteur)
    ensure_schema(desk)
    ident = str(data.get('delegation') or '')
    rows = _rows(desk, 'SELECT * FROM situation56120_delegations WHERE id=?', (ident,))
    if not rows or (rows[0]['titulaire'] != a.compte and a.role != 'administrateur') or est_confrere(desk.c['state_dir'], a.compte):
        raise Stop('delegation_introuvable')
    d = rows[0]
    if d['etat'] not in ('active', 'programmee'):
        raise Stop('delegation_deja_close')
    stamp = _iso()
    motif = str(data.get('motif') or '')[:200]
    desk.db.execute("UPDATE situation56120_delegations SET etat='revoquee',revoquee_le=?,revoquee_par=?,motif=?,maj_le=? WHERE id=? AND etat IN ('active','programmee')",
                    (stamp, a.compte, motif, stamp, ident))
    journaliser(desk, a.compte, 'delegation_revoquee', absence=d['absence'], delegation=ident, detail={'motif': motif})
    desk.db.commit()
    desk.audit('situation56120_revocation', {'id': ident, 'confrere': d['confrere'], 'par': a.compte})
    return vue_delegation(desk, _rows(desk, 'SELECT * FROM situation56120_delegations WHERE id=?', (ident,))[0])


def _etat_effectif(d, aujourd=None):
    if d['etat'] != 'active':
        return d['etat']
    j = (aujourd or jour(d['fuseau'])).isoformat()
    if j > d['fin']:
        return 'expiree'
    if j < d['debut']:
        return 'programmee'
    return 'active'


def expirer(desk):
    """Fin de période atteinte : la délégation passe « expirée » (consigné une fois). Le contrôle des accès n'attend pas cette écriture."""
    for d in _rows(desk, "SELECT * FROM situation56120_delegations WHERE etat='active'"):
        if _etat_effectif(d) == 'expiree':
            desk.db.execute("UPDATE situation56120_delegations SET etat='expiree',maj_le=? WHERE id=? AND etat='active'", (_iso(), d['id']))
            journaliser(desk, 'systeme', 'delegation_expiree', absence=d['absence'], delegation=d['id'])
    if desk.db.in_transaction:
        desk.db.commit()


def vue_delegation(desk, d):
    etat = _etat_effectif(d)
    infos = {c['compte']: c for c in _rows(desk, 'SELECT * FROM situation56120_confreres')}
    nom = {k: v['nom'] for k, v in infos.items()}
    matters = _matters(desk)
    return {'id': d['id'], 'absence': d['absence'], 'titulaire': d['titulaire'], 'confrere': d['confrere'], 'confrere_nom': nom.get(d['confrere'], d['confrere']),
            'dossiers': [{'id': x, 'libelle': _libelle(matters.get(x)) or x} for x in _json(d['dossiers'], [])],
            'operations': _json(d['operations'], []), 'operations_libelles': [OPERATIONS[o] for o in _json(d['operations'], []) if o in OPERATIONS],
            'debut': d['debut'], 'fin': d['fin'], 'etat': etat, 'etat_libelle': ETATS_DELEGATION.get(etat, etat), 'revoquee_le': d['revoquee_le'],
            'revocable': etat in ('active', 'programmee'), 'cree_le': d['cree_le'], 'motif': d['motif'],
            'ordre_professionnel': (infos.get(d['confrere']) or {}).get('ordre_professionnel', '')}


def delegations_recues(desk, acteur):
    """Vue du confrère : ses délégations (actives et programmées d'abord) ; rien pour un autre compte."""
    a = acteur_de(acteur)
    if not pret(desk) or not est_confrere(desk.c['state_dir'], a.compte):
        return []
    out = [vue_delegation(desk, d) for d in _rows(desk, 'SELECT * FROM situation56120_delegations WHERE confrere=? ORDER BY cree_le DESC LIMIT 20', (a.compte,))]
    return sorted(out, key=lambda d: (d['etat'] not in ('active', 'programmee'), d['debut']))


# ------------------------------------------------------------------------------------------------ contrôle des accès (appelé par membres5650)
def _lecture_seule(state_dir):
    return sqlite3.connect('file:%s?mode=ro' % (Path(str(state_dir)) / 'desk.sqlite3').as_posix(), uri=True, timeout=2)


def _actives(db, compte):
    try:
        rows = db.execute("SELECT titulaire,role_titulaire,dossiers,operations,debut,fin,fuseau,etat FROM situation56120_delegations WHERE confrere=? AND etat='active'",
                          (compte,)).fetchall()
    except sqlite3.OperationalError as ex:
        if 'no such table' in str(ex):
            return []
        raise
    out = []
    for t, role, dossiers, ops, debut, fin, fuseau, etat in rows:
        d = {'titulaire': t, 'role_titulaire': role, 'dossiers': _json(dossiers, []), 'operations': _json(ops, []), 'debut': debut, 'fin': fin, 'fuseau': fuseau, 'etat': etat}
        if _etat_effectif(d) == 'active':
            out.append(d)
    return out


def delegations_actives(state_dir, compte):
    try:
        db = _lecture_seule(state_dir)
    except sqlite3.Error:
        raise Stop('controle_acces_indisponible') from None
    try:
        return _actives(db, compte)
    except sqlite3.Error:
        raise Stop('controle_acces_indisponible') from None
    finally:
        db.close()


def _tous_les_dossiers(state_dir):
    """Identifiants du registre complet des dossiers (emplacement noté par ``ensure_schema``) ; illisible : refus (jamais « aucun masque »)."""
    from .common import load_matters
    try:
        db = _lecture_seule(state_dir)
        try:
            row = db.execute("SELECT valeur FROM situation56120_meta WHERE cle='registre'").fetchone()
        finally:
            db.close()
        meta = json.loads(row[0]) if row else {}
        if not meta.get('matters_file'):
            raise Stop('controle_acces_indisponible')
        rows = load_matters({'matters_file': meta['matters_file'], 'state_dir': str(state_dir), 'nextcloud': {'roots': meta.get('roots') or ['/']}}, unfiltered=True)
        return {str(r['id']) for r in rows}
    except Stop:
        raise
    except Exception:   # noqa: BLE001
        raise Stop('controle_acces_indisponible') from None


def masques_confrere(state_dir, compte):
    """Dossiers masqués pour un confrère désigné : tous, sauf ceux de ses délégations ACTIVES (révocation et expiration relues ici, à chaque
    appel), chacun restant visible du titulaire ; l'élément sans dossier (``''``) est masqué aussi."""
    from . import membres5650
    permis = set()
    designes = set(_registre(state_dir).get('confreres') or ())
    for d in delegations_actives(state_dir, compte):
        if d['titulaire'] in designes or d['titulaire'] == compte:
            continue
        caches_titulaire = membres5650.hidden_for(state_dir, d['titulaire'], d['role_titulaire'])
        permis |= {x for x in d['dossiers'] if x not in caches_titulaire}
    return frozenset((_tous_les_dossiers(state_dir) - permis) | {''})


def droits_confrere(state_dir, compte, role):
    """Droits d'un confrère désigné : réunion, sur ses délégations actives, des droits liés aux opérations choisies ET détenus par le titulaire ;
    jamais envoyer, valider, facturer, régler, exporter, supprimer ni gérer les comptes ; un retrait propre au compte l'emporte."""
    from . import membres5650
    out = {r: False for r in membres5650.RIGHT_IDS}
    reg = _registre(state_dir)
    designes = set(reg.get('confreres') or ())
    propres = (reg.get('droits') or {}).get(str(compte), {})
    for d in delegations_actives(state_dir, compte):
        if d['titulaire'] in designes or d['titulaire'] == compte:
            continue
        titulaire = membres5650.effective_rights(state_dir, d['titulaire'], d['role_titulaire'])
        for op in d['operations']:
            for droit in DROITS_PAR_OPERATION.get(op, ()):
                if titulaire.get(droit) and propres.get(droit) is not False:
                    out[droit] = True
    return out


# Liste d'AUTORISATION d'un confrère désigné (refus par défaut ; toute route absente d'ici est refusée, de façon neutre, comme une route
# inexistante — ``membres5650.refus_neutre``). Une route nouvelle du logiciel reste donc fermée au confrère tant qu'elle n'est pas ajoutée.
PAGES_CONFRERE = ('/aujourdhui', '/dossier', '/a-relire', '/documents/edit')          # GET seulement ; dossier, fichier : délégués (contrôle central)
PAGES_LIBRES = ('/connexion', '/deconnexion', '/sw.js')
API_GET_CONFRERE = ('m56120/situation/etat', 'm56120/situation/situation', 'm56120/situation/fiche', 'm56120/situation/documents',
                    'm567/profile')
API_POST_PERSONNELS = ('m5631/langue',)
API_POST_PERSONNELS_PREFIXES = ('m56109/apparence/',)
API_POST_PREPARER = ('m5651/lacune', 'm5651/document/classer')                      # informations à fournir, classement d'un document du dossier
API_POST_PREPARER_PREFIXES = ('m5634/agenda/', 'm5625/agenda/', 'm5689/agenda/')     # tâches et rendez-vous des dossiers délégués (droit « agenda »)
ACTIONS_PREPARER = frozenset({'create_agenda_event', 'edit_agenda_event', 'edit_work_task', 'update_work_task', 'confirm_task'})


def _relecture_lecture(api):
    """File « À relire » en lecture (liste et détail ; chaque élément reste filtré par les dossiers délégués) ; aucune décision."""
    from .relecture56100 import PREFIXE, autoriser_route
    return (api == PREFIXE or api.startswith(PREFIXE + '/')) and api.split('/')[-1] != 'filtres' and autoriser_route('avocat', 'GET', api)


def route_permise(state_dir, compte, method, path, action=''):
    """Liste d'autorisation d'un confrère désigné : lecture des dossiers délégués (fiche, documents, agenda et tâches par la page du dossier),
    « À relire » en lecture, routes de la situation ; écritures seulement pour les opérations déléguées (« Préparer » : tâches, agenda,
    informations du dossier ; « Déposer un brouillon » : dépôt) ; tout le reste est refusé."""
    from . import membres5650
    from .standalone_auth import normalize
    chemin = (normalize(path) or '').split('?', 1)[0].rstrip('/') or '/'
    api = chemin[len('/api440/'):] if chemin.startswith('/api440/') else ''
    if chemin.startswith('/static/') or chemin in PAGES_LIBRES or chemin.startswith('/connexion/'):
        return True
    if method in ('GET', 'HEAD'):
        if api:
            return api in API_GET_CONFRERE or _relecture_lecture(api)
        return chemin in PAGES_CONFRERE
    if method != 'POST':
        return False
    if api in API_POST_PERSONNELS or api.startswith(API_POST_PERSONNELS_PREFIXES):
        return True
    try:
        ops = set()
        for d in delegations_actives(state_dir, compte):
            ops |= set(d['operations'])
    except Stop:
        return False
    if 'deposer' in ops and (api in membres5650.DEPOSIT_API or (chemin == '/action' and action in membres5650.DEPOSIT_ACTIONS)):
        return True
    if 'preparer' in ops and (api in API_POST_PREPARER or api.startswith(API_POST_PREPARER_PREFIXES)
                              or (chemin == '/action' and action in ACTIONS_PREPARER)):
        return True
    return False


def operation_requise(method, path, action=''):
    """5.6.121 (audit 5.6.120, B120-01) : opération déléguée en jeu dans une écriture d'un confrère (« preparer », « deposer ») ; ``''`` pour
    une lecture ou un réglage personnel ; ``'indeterminee'`` pour ``/action`` dont l'action n'a pas pu être lue (refusée ensuite : jamais
    « rien à contrôler »). La visibilité d'un dossier ne suffit pas à autoriser une écriture."""
    from . import membres5650
    from .standalone_auth import normalize
    if method != 'POST':
        return ''
    chemin = (normalize(path) or '').split('?', 1)[0].rstrip('/') or '/'
    api = chemin[len('/api440/'):] if chemin.startswith('/api440/') else ''
    if api in membres5650.DEPOSIT_API or (chemin == '/action' and action in membres5650.DEPOSIT_ACTIONS):
        return 'deposer'
    if api in API_POST_PREPARER or api.startswith(API_POST_PREPARER_PREFIXES) or (chemin == '/action' and action in ACTIONS_PREPARER):
        return 'preparer'
    if chemin == '/action':
        return 'indeterminee'
    return ''


def operation_sur_dossiers(state_dir, compte, operation, dossiers):
    """5.6.121 (B120-01) : autorisation par couple (opération, dossier), relue avant l'effet : chaque dossier désigné doit relever d'une
    délégation ACTIVE qui porte CETTE opération, avec les droits actuels du titulaire et sans retrait propre au confrère. L'union des
    délégations (droits de l'une, dossiers de l'autre) n'autorise rien. Aucun dossier résolu, ou opération inconnue : refus."""
    from . import membres5650
    if not dossiers:
        return False
    registre = _registre(state_dir)
    designes = set(registre.get('confreres') or ())
    propres = (registre.get('droits') or {}).get(str(compte), {})
    requis = DROITS_PAR_OPERATION.get(operation)
    if requis is None or any(propres.get(r) is False for r in requis):
        return False
    permis = set()
    for d in delegations_actives(state_dir, compte):
        if operation not in d['operations'] or d['titulaire'] in designes or d['titulaire'] == compte:
            continue
        droits = membres5650.effective_rights(state_dir, d['titulaire'], d['role_titulaire'])
        if any(not droits.get(r) for r in requis):
            continue
        caches = membres5650.hidden_for(state_dir, d['titulaire'], d['role_titulaire'])
        permis.update(mid for mid in d['dossiers'] if mid not in caches)
    return set(dossiers) <= permis


def dossiers_du_courriel(state_dir, cle):
    """5.6.121 (B120-01) : dossiers que le serveur rattache au courriel de clé ``cle`` (résolveur canonique ``messages5697.dossiers_par_cle`` :
    éléments de travail, liens du portefeuille, projet de réponse, registre des dossiers, rapport de l'agent), lus pour le contrôle central. Clé mal formée : aucun dossier ; base illisible : ``None`` (l'appelant refuse, jamais « aucun dossier »). Les
    correspondances conservées (qui exigent le compte de la boîte) ne sont relues que par le service (``controler_depot``).
    Connexion ordinaire (comme le journal des interventions) : le résolveur prépare au besoin le schéma additif du registre des dossiers
    (``dossiers5697.ensure_schema``) ; rien d'autre n'est écrit."""
    from types import SimpleNamespace
    from .messages5697 import CLE, dossiers_par_cle
    cle = str(cle or '')
    if not CLE.match(cle):
        return frozenset()
    try:
        db = sqlite3.connect(str(Path(str(state_dir)) / 'desk.sqlite3'), timeout=2)
    except sqlite3.Error:
        return None
    try:
        db.row_factory = sqlite3.Row
        return frozenset(dossiers_par_cle(SimpleNamespace(db=db, c={'state_dir': str(state_dir)}), [cle]).get(cle, ()))
    except Exception:   # noqa: BLE001 — registre illisible : refus
        return None
    finally:
        db.close()


def controler_depot(desk, compte, role, data):
    """5.6.121 (B120-01) : dépôt d'un brouillon (``m5628/brouillon``) par un confrère désigné, décidé au moment de l'effet par couple
    (« deposer », dossier). Dossiers du dépôt : celui que déclare le corps et, si le brouillon répond à un courriel ou le transfère, ceux que
    le serveur rattache à ce courriel (clé canonique : compte de la boîte, dossier IMAP, UIDVALIDITY, UID ; résolveur ``messages5697``).
    Chacun doit relever d'une délégation active qui porte « Déposer » ; dossier indéterminé ou courriel non identifiable : refus neutre
    (``route_inconnue``, même réponse qu'une route inexistante). Tout autre compte : rien (aucun changement)."""
    from . import membres5650
    from .messages5697 import CLE, cle_canonique, compte_de, dossiers_par_cle
    etat = desk.c['state_dir']
    try:
        if role == 'administrateur' or not membres5650.is_confrere(etat, compte):
            return
    except Stop:   # registre des membres illisible : contrôle impossible (même refus que le contrôle central)
        raise Stop('controle_acces_indisponible') from None
    dossiers = {str(data.get(k) or '').strip() for k in membres5650.MATTER_KEYS} - {''}
    cles = [str(data.get(k) or '') for k in ('mail_key', 'key') if CLE.match(str(data.get(k) or ''))]
    if str(data.get('mode') or '') in ('repondre', 'repondre_tous', 'transferer') and data.get('source_uid'):
        cfg = desk.c.get('mail') or {}
        uid, validite = str(data.get('source_uid') or ''), str(data.get('source_uidvalidity') or '')
        if not re.fullmatch(r'\d{1,12}', uid) or not re.fullmatch(r'\d{1,12}', validite):
            raise Stop('route_inconnue')          # courriel désigné sans identité complète : son dossier ne peut pas être établi
        cles.append(cle_canonique(compte_de(cfg), str(data.get('source_folder') or cfg.get('inbox') or 'INBOX'), validite, uid))
    if cles:
        try:
            for valeurs in dossiers_par_cle(desk, cles).values():
                dossiers |= set(valeurs)
        except Exception:   # noqa: BLE001 — registre illisible : refus
            raise Stop('route_inconnue') from None
    if not operation_sur_dossiers(etat, compte, 'deposer', dossiers):
        raise Stop('route_inconnue')


def consigner_acces(state_dir, compte, env, path, args, dossiers):
    """Journal des demandes d'un confrère désigné : toute écriture (consignée avant d'être servie ; journal impossible → refus) et les pages
    consultées (une fois par page et par dossier toutes les dix minutes)."""
    from .standalone_auth import normalize
    methode = str(env.get('REQUEST_METHOD') or 'GET')
    chemin = (normalize(path) or '').split('?', 1)[0]
    if chemin.startswith('/static/'):
        return True
    lecture = methode in ('GET', 'HEAD')
    synthese = chemin.startswith('/api440/m56120/situation/') and chemin.rsplit('/', 1)[-1] in ('fiche', 'documents')   # synthèse ouverte : consignée aussi
    if lecture and not synthese and (chemin.startswith(('/api', '/live/')) or chemin in ('/connexion', '/deconnexion')):
        return True
    cible = ','.join(sorted(str(x) for x in dossiers if x))[:400]
    if lecture:
        cle = (str(state_dir), compte, chemin, cible)
        with _VERROU:
            if _VUS.get(cle, 0) > time.time() - JOURNAL_GET_SECONDES:
                return True
            if len(_VUS) > 2048:
                _VUS.clear()
            _VUS[cle] = time.time()
    try:
        db = sqlite3.connect(str(Path(str(state_dir)) / 'desk.sqlite3'), timeout=2)
        try:
            delegation = ''
            for (ident, ds) in db.execute("SELECT id,dossiers FROM situation56120_delegations WHERE confrere=? AND etat='active' ORDER BY cree_le DESC", (compte,)):
                if not dossiers or set(dossiers) & set(_json(ds, [])):
                    delegation = ident
                    break
            detail = {'action': str(args.get('action') or '')[:60]} if args.get('action') else {}
            for un in (sorted({str(x) for x in dossiers if x}) or ['']):   # une ligne par dossier désigné
                db.execute('INSERT INTO situation56120_journal(at,compte,action,delegation,dossier,methode,chemin,detail) VALUES(?,?,?,?,?,?,?,?)',
                           (_iso(), compte, 'consultation' if lecture else 'intervention', delegation, un, methode, chemin[:300], json.dumps(detail)))
            db.commit()
        finally:
            db.close()
        return True
    except sqlite3.Error:
        return lecture   # une consultation non consignée passe ; une écriture non consignée est refusée


def journaliser(desk, compte, action, absence='', delegation='', dossier='', detail=None):
    """Événement de la suppléance (sans commit : l'appelant valide dans la même transaction)."""
    for un in (sorted({x for x in str(dossier or '').split(',') if x}) or ['']):   # une ligne par dossier : le filtre des dossiers réservés vaut à l'export
        desk.db.execute('INSERT INTO situation56120_journal(at,compte,action,absence,delegation,dossier,detail) VALUES(?,?,?,?,?,?,?)',
                        (_iso(), str(compte), action, absence, delegation, un, json.dumps(detail or {}, ensure_ascii=False)))


# ------------------------------------------------------------------------------------------------ 5. compte rendu au retour
LIBELLES_JOURNAL = {'consultation': 'Page consultée', 'intervention': 'Action demandée', 'delegation_creee': 'Délégation créée',
                    'delegation_revoquee': 'Délégation révoquée', 'delegation_expiree': 'Délégation expirée', 'delegation_terminee': 'Délégation close au retour',
                    'absence_preparee': 'Relais organisé', 'absence_close': 'Relais clos, droits repris', 'transmission': 'Dossier transmis', 'client_informe': 'Client informé (case cochée)',
                    'client_informe_retire': 'Case « client informé » décochée', 'resume_ia': 'Résumé IA ajouté', 'confrere_designe': 'Confrère désigné',
                    'confrere_retire': 'Désignation retirée', 'verifie': 'Intervention vérifiée',
                    'export_reprise': 'Dossier de reprise exporté (ZIP)'}


def _ligne_journal(r):
    return {'id': r['id'], 'at': r['at'], 'compte': r['compte'], 'action': r['action'], 'action_libelle': LIBELLES_JOURNAL.get(r['action'], r['action']),
            'dossier': r['dossier'], 'methode': r['methode'], 'chemin': r['chemin'], 'detail': _json(r['detail'], {}), 'verifie_le': r['verifie_le'],
            'verifie_par': r['verifie_par']}


def journal(desk, acteur, absence_id):
    a = acteur_de(acteur)
    r = _absence(desk, a, absence_id)
    ids = [d['id'] for d in _rows(desk, 'SELECT id FROM situation56120_delegations WHERE absence=?', (r['id'],))]
    marques = ','.join('?' * len(ids)) or "''"
    rows = _rows(desk, 'SELECT * FROM situation56120_journal WHERE absence=? OR delegation IN (%s) ORDER BY id' % marques, [r['id']] + ids)
    return [_ligne_journal(x) for x in rows]


def compte_rendu(desk, acteur, absence_id):
    """Ce qui a été accompli (actions consignées du confrère), documents déposés avec leurs justificatifs, nouvelles décisions et échéances,
    actions restantes ; sans IA."""
    a = acteur_de(acteur)
    r = _absence(desk, a, absence_id)
    expirer(desk)
    delegs = _rows(desk, 'SELECT * FROM situation56120_delegations WHERE absence=? ORDER BY cree_le', (r['id'],))
    confreres_ = sorted({d['confrere'] for d in delegs})
    debut_iso = min([r['debut']] + [d['debut'] for d in delegs])
    lignes = journal(desk, a, r['id'])
    interventions = [x for x in lignes if x['action'] == 'intervention']
    consultations = [x for x in lignes if x['action'] == 'consultation']
    masques = _masques(desk, a)
    dossiers = [x for x in r['dossiers'] if x not in masques]
    marques = ','.join('?' * len(dossiers)) or "''"
    depuis = debut_iso + 'T00:00:00'
    comptes = ','.join('?' * len(confreres_)) or "''"
    deposes = [{'titre': x['title'], 'dossier': x['matter_id'], 'chemin': x['path'], 'empreinte': x['sha256'], 'le': x['created'], 'etat_relecture': x['review_state'],
                'source': _source('livrable', x['id'], 'Document préparé par le confrère', '/a-relire')}
               for x in _rows(desk, 'SELECT id,title,matter_id,path,sha256,created,review_state FROM prepared_items5689 WHERE matter_id IN (%s) AND owner IN (%s) AND created>=? '
                                    'ORDER BY created' % (marques, comptes), dossiers + confreres_ + [depuis])]
    taches = [{'titre': x['title'], 'dossier': x['matter'], 'echeance': x['due'], 'etat': x['status'], 'source': _source('tache', x['id'], 'Tâche créée par le confrère', '/taches')}
              for x in _rows(desk, 'SELECT t.id,t.title,t.matter,t.due,t.status FROM tasks t JOIN taches5688 x ON x.task_id=t.id WHERE x.createur IN (%s) AND t.matter IN (%s) '
                                   'AND t.created>=? ORDER BY t.created' % (comptes, marques), confreres_ + dossiers + [depuis])]
    remises = [{'dossier': x['matter'], 'etat': x['etat'], 'le': x['created'], 'fichiers': _json(x['fichiers'], []), 'preuve': _json(x['preuve'], {}),
                'source': _source('remise', x['id'], 'Remise préparée par le confrère', _lien_dossier(x['matter'], 'gestion'))}
               for x in _rows(desk, 'SELECT id,matter,etat,created,fichiers,preuve FROM remises5697 WHERE cree_par IN (%s) AND matter IN (%s) AND created>=?'
                                    % (comptes, marques), confreres_ + dossiers + [depuis])]
    echeances = [{'dossier': x['matter'], 'date': x['due'], 'statut': 'confirmee' if x['status'] in ('confirmee', 'manuel') else 'a_verifier',
                  'libelle': str(x['rule_id']).replace('_', ' '), 'source': _source('echeance', x['id'], 'Échéance inscrite pendant l’absence', '/echeances?dossier=' + x['matter'])}
                 for x in _rows(desk, 'SELECT id,matter,due,status,rule_id FROM deadlines450 WHERE matter IN (%s) AND created>=? AND status NOT IN (\'annulee\') ORDER BY due'
                                % marques, dossiers + [depuis])]
    for x in echeances:
        x['statut_libelle'] = STATUTS[x['statut']]
    decisions = [{'dossier': x['matter'], 'texte': x['text'], 'auteur': x['author'], 'le': x['created'],
                  'source': _source('decision_cabinet', x['id'], 'Décision du cabinet', _lien_dossier(x['matter'], 'faits'))}
                 for x in _rows(desk, 'SELECT id,matter,text,author,created FROM d51_cabinet_decisions WHERE matter IN (%s) AND created>=? ORDER BY created' % marques,
                                dossiers + [depuis])]
    from .fiche460 import doc_href
    decisions += [{'dossier': x['matter'], 'texte': '%s : %s' % (x['nature'], x['name']), 'auteur': 'document', 'le': x['updated'],
                   'source': _source('document', x['path'], x['name'], doc_href(x['path'], x['matter']))}
                  for x in _rows(desk, "SELECT matter,path,name,nature,updated FROM d51_documents WHERE matter IN (%s) AND nature IN ('jugement','ordonnance','arret') AND updated>=?"
                                 % marques, dossiers + [depuis])]
    fuseau = r['fuseau']
    aujourd = jour(fuseau)
    restantes = []
    if dossiers:
        try:
            suite = affaires(desk, a, aujourd.isoformat(), (aujourd + timedelta(days=30)).isoformat(), 0, dossiers=dossiers)
            restantes = suite['items']
        except Stop:
            restantes = []
    vue = vue_absence(desk, a, r)
    acces = [dict(vue_delegation(desk, d), revoquee_par=d['revoquee_par']) for d in delegs]
    suivis = []
    for x in vue['dossiers']:
        suivis.append(dict(x, interventions=sum(1 for i in interventions if x['id'] in i['dossier'].split(',')),
                           consultations=sum(1 for i in consultations if x['id'] in i['dossier'].split(',')),
                           confreres=sorted({d['confrere'] for d in delegs if x['id'] in _json(d['dossiers'], [])})))
    exports = [dict(x, source=_source('journal', x['id'], 'Dossier de reprise exporté (ZIP)', '')) for x in lignes if x['action'] == 'export_reprise']
    return {'absence': vue, 'confreres': confreres_, 'dossiers_suivis': suivis, 'acces_accordes': acces, 'documents_transmis': exports,
            'interventions': interventions, 'consultations': len(consultations),
            'a_verifier': sum(1 for x in interventions if not x['verifie_le']), 'documents_deposes': deposes, 'taches_creees': taches, 'remises': remises,
            'nouvelles_echeances': echeances, 'nouvelles_decisions': decisions, 'actions_restantes': restantes, 'journal': lignes, 'sans_ia': True,
            'genere_le': _iso()}


def verifier(desk, acteur, data):
    """Le titulaire marque des interventions du confrère comme vérifiées (file « À relire » → transmissions à vérifier)."""
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    r = _absence(desk, a, data.get('absence'))
    ids = data.get('ids')
    if not isinstance(ids, list):
        raise Stop('route_inconnue')
    delegs = [d['id'] for d in _rows(desk, 'SELECT id FROM situation56120_delegations WHERE absence=?', (r['id'],))]
    n = 0
    stamp = _iso()
    for i in ids[:500]:
        try:
            i = int(i)
        except (TypeError, ValueError):
            continue
        cur = desk.db.execute("UPDATE situation56120_journal SET verifie_le=?,verifie_par=? WHERE id=? AND action='intervention' AND verifie_le='' AND delegation IN (%s)"
                              % (','.join('?' * len(delegs)) or "''"), [stamp, a.compte, i] + delegs)
        n += cur.rowcount
    desk.db.commit()
    return {'verifies': n}


def a_verifier(desk, acteur):
    """Nombre d'interventions de confrères non encore vérifiées, sur les absences de l'acteur (bandeau de la file « À relire »)."""
    a = acteur_de(acteur)
    if not pret(desk):
        return []
    rows = _rows(desk, "SELECT a.id, COUNT(j.id) AS n FROM situation56120_relais a JOIN situation56120_delegations d ON d.absence=a.id "
                       "JOIN situation56120_journal j ON j.delegation=d.id AND j.action='intervention' AND j.verifie_le='' WHERE a.titulaire=? GROUP BY a.id", (a.compte,))
    return [{'absence': x['id'], 'nombre': x['n']} for x in rows if x['n']]


def clore(desk, acteur, data):
    """Retour de l'avocat : toutes les délégations de l'absence sont closes (droits repris immédiatement), l'absence est close. Rien n'est supprimé."""
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    r = _absence(desk, a, data.get('absence'), ecriture=True)
    stamp = _iso()
    for d in _rows(desk, "SELECT id FROM situation56120_delegations WHERE absence=? AND etat IN ('active','programmee')", (r['id'],)):
        desk.db.execute("UPDATE situation56120_delegations SET etat='terminee',revoquee_le=?,revoquee_par=?,motif='retour du titulaire',maj_le=? WHERE id=?",
                        (stamp, a.compte, stamp, d['id']))
        journaliser(desk, a.compte, 'delegation_terminee', absence=r['id'], delegation=d['id'])
    desk.db.execute("UPDATE situation56120_relais SET etat='terminee',close_le=?,close_par=?,revision=revision+1,maj_le=? WHERE id=?", (stamp, a.compte, stamp, r['id']))
    journaliser(desk, a.compte, 'absence_close', absence=r['id'])
    desk.db.commit()
    desk.audit('situation56120_close', {'absence': r['id'], 'par': a.compte})
    return vue_absence(desk, a, _absence(desk, a, r['id']))


# ------------------------------------------------------------------------------------------------ résumé facultatif par l'IA
def ia_en_pause(desk):
    try:
        from .arret5643 import global_paused, manual_paused
        return bool(manual_paused(desk) or global_paused(desk))
    except Exception:   # noqa: BLE001
        return False


def resumer(desk, acteur, data, modele=None):
    """Résumé facultatif rédigé par l'IA à partir de la fiche construite par le code (texte seul), marqué comme tel. IA en pause : refus lisible,
    la fiche reste complète. ``modele(messages) -> (texte, nom du modèle)`` : injectable (essais)."""
    a = acteur_de(acteur)
    _exiger_titulaire(desk, a)
    r = _absence(desk, a, data.get('absence'), ecriture=True)
    mid = _dossier_visible(desk, a, data.get('dossier'))
    if mid not in r['dossiers']:
        raise Stop('dossier_hors_absence')
    if ia_en_pause(desk):
        raise Stop('ia_en_pause')
    f = fiche(desk, a, mid, r['id'])
    texte = '\n'.join('%s :\n%s' % (s['titre'], '\n'.join('- ' + l['texte'] for l in s['lignes'])) for s in f['sections'])
    consignes = ('Tu résumes, en français et en cinq phrases au plus, la fiche de reprise ci-dessous pour un confrère qui reprend le dossier. '
                 'N’ajoute AUCUNE date, aucun fait, aucun nom qui ne figure pas dans la fiche ; signale ce qui est « à vérifier ». Pas de conseil juridique.')
    messages = [{'role': 'system', 'content': consignes}, {'role': 'user', 'content': texte[:20000]}]
    try:
        if modele is not None:
            sortie, nom = modele(messages)
        else:
            from .model import Model, routed_config
            cfg = routed_config(desk.c, 'document_drafting')
            m = Model(cfg)
            sortie = m.complete(messages, temperature=0.1, max_tokens=700)
            nom = getattr(m, 'last_model', '') or cfg.get('model', '')
    except Stop as ex:
        if str(ex).split(':')[0] in MESSAGES:
            raise
        raise Stop('ia_indisponible') from None
    except Exception:   # noqa: BLE001
        raise Stop('ia_indisponible') from None
    sortie = str(sortie or '').strip()[:4000]
    if not sortie:
        raise Stop('ia_indisponible')
    from .fiabilite135 import interne   # 5.6.135 (LOI-4)
    sortie = interne(desk, sortie, [x for x in texte.split('\n') if x.strip()], mid)
    desk.db.execute('INSERT OR IGNORE INTO situation56120_dossiers(absence,dossier) VALUES(?,?)', (r['id'], mid))
    desk.db.execute('UPDATE situation56120_dossiers SET resume_ia=?,resume_ia_le=?,resume_ia_modele=? WHERE absence=? AND dossier=?',
                    (sortie, _iso(), str(nom or '')[:80], r['id'], mid))
    journaliser(desk, a.compte, 'resume_ia', absence=r['id'], dossier=mid, detail={'modele': str(nom or '')[:80]})
    desk.db.commit()
    return fiche(desk, a, mid, r['id'])

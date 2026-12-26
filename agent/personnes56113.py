"""5.6.113 (RGPD) : « Données d'une personne » — droits d'accès, de rectification, d'effacement et de portabilité.

Page ``/donnees-personne`` (administrateur ; Toutes les fonctions et rubrique « Données et conservation »).

- Recherche d'une personne (nom, adresse, téléphone, référence : jusqu'à cinq termes) dans TOUTES les bases SQLite du dossier d'état
  (``*.sqlite3``, ouvertes par ``sqlite3.connect`` seulement) — courriels analysés, dossiers, notes, réunions, conversations et mémoire de
  l'agent, mémoire juridique, agenda et tâches, contacts, Open WebUI (ce qu'AxiorHub en garde), Ordalie (traces), journaux… — et dans les
  fichiers texte du dossier d'état (rapports d'analyse des courriels, etc.). Bornée (lignes par table, total, durée) et paginée par module.
  Résultat : par module, nombre et extraits courts. Les lignes d'un dossier réservé sont marquées ; l'administrateur voit tout, et chaque
  recherche qui touche un dossier réservé est inscrite au journal d'audit (sans contenu).
- « Exporter » : archive ZIP lisible (manifeste JSON, un fichier JSON par module, fichiers trouvés), horodatée, téléchargée par
  l'administrateur.
- « Effacer » et « Anonymiser » : JAMAIS automatiquement ni en lot implicite. D'abord un APERÇU qui liste précisément, module par module et
  table par table, ce qui sera supprimé ou anonymisé (et ce qui ne le sera pas, avec le motif) ; puis l'exécution, seulement avec le jeton de
  cet aperçu, la phrase de confirmation, la reconnaissance du caractère irréversible et, pour les éléments d'un dossier, la lecture du
  rappel de l'obligation de conservation de l'avocat. Les données ont changé entre l'aperçu et l'exécution : refus, nouvel aperçu.
  · effacer : une ligne autonome est supprimée ; une ligne d'un dossier est anonymisée sauf choix exprès « effacer aussi les éléments de
    dossier » ; une ligne dont d'autres tables dépendent (clé étrangère), ou d'une table de fonctionnement, est anonymisée (intégrité) ;
  · anonymiser : chaque occurrence est remplacée par un pseudonyme stable (« Personne-XXXXXX », le même pour la même personne) ;
  · jamais modifiés : journaux d'audit (traçabilité, chaîne d'empreintes), comptes d'utilisateurs (Paramètres › Cabinet, comptes) ;
  · fichiers : contenu anonymisé, fichier gardé. Contrôle d'intégrité (clés étrangères, intégrité rapide) avant validation : sinon rien.
- Journal de chaque demande (date, type, modules, nombres, résultat) : JAMAIS les termes cherchés ni le contenu.
- Données hors d'AxiorHub (messagerie, Nextcloud, Open WebUI lui-même, Ordalie, comptes Google et Microsoft, sauvegardes, fournisseurs
  d'IA) : listées « à traiter aussi dans … » avec la marche à suivre.
"""
from datetime import datetime, timezone
import hashlib
import hmac
from html import escape as e
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import zipfile

from .common import Stop

JOURNAL = 'personnes56113_demandes'
SCHEMA = ('CREATE TABLE IF NOT EXISTS personnes56113_demandes(id INTEGER PRIMARY KEY, at TEXT NOT NULL, type TEXT NOT NULL, par TEXT NOT NULL, '
          "modules TEXT NOT NULL DEFAULT '[]', resultat TEXT NOT NULL DEFAULT '{}', statut TEXT NOT NULL)")
TERMES_MAX, TERME_MIN, TERME_LONG = 5, 3, 120
PAR_TABLE = 200          # lignes lues au plus par table et par recherche
TOTAL_MAX = 5000         # lignes au plus par recherche (au-delà : résultat partiel, action refusée)
DUREE_MAX = 25.0         # secondes au plus par recherche
EXTRAITS = 10            # extraits par page et par module
EXTRAIT_LONG = 160
FICHIER_MAX = 2_000_000
FICHIERS_MAX = 5000
EXTENSIONS = ('.json', '.txt', '.md', '.eml', '.html', '.htm', '.csv', '.ics', '.vcf', '.xml', '.log')
DOSSIERS_EXCLUS = ('secrets', 'cles', 'vault', 'exports', 'sauvegardes', 'backups', 'tmp', 'cache', '__pycache__', 'modeles', 'models', 'outils')
PLAN_DUREE = 900         # secondes de validité d'un aperçu
PREFIXE_PSEUDO = 'Personne-'
COLONNES_DOSSIER = ('matter', 'matter_id', 'matter_ref', 'matter_key', 'dossier', 'dossier_id', 'reference_dossier')
EXCLUES = frozenset((JOURNAL, 'sorties56113', 'flux5689', 'policy_decisions5689', 'sqlite_sequence', 'sqlite_stat1', 'schema_migrations'))
PROTEGEES = frozenset(('jobs', 'settings', 'deferred_jobs569', 'docs', 'search', 'directories'))   # tables de fonctionnement : anonymiser seulement
CONFIRMATIONS = {'effacer': 'EFFACER', 'anonymiser': 'ANONYMISER'}

# (identifiant, libellé, motifs de nom de table) — le premier module dont un motif figure dans le nom de la table l'emporte
MODULES = (
    ('journaux', 'Journaux', ('audit', '_journal', 'journal_', '_log', 'log_', 'traces', '_events', 'history')),
    ('openwebui', 'Open WebUI (liens et copies gardés par AxiorHub)', ('openwebui',)),
    ('ordalie', 'Ordalie (traces)', ('ordalie',)),
    ('reunions', 'Réunions (transcriptions, comptes rendus)', ('reunion', 'transcri', 'appels', 'meeting', 'dictee')),
    ('memoire_juridique', 'Mémoire juridique', ('legal_memory', 'legal_', 'knowledge', 'assertion', 'memoire5688', 'case_facts', 'case_briefs')),
    ('agent', 'Conversations et mémoire de l’agent', ('assistant_', 'conversations', 'memoire', 'cockpit', 'mission', 'pseudo540', 'chatgpt', 'claude', 'seances56130')),
    ('notes', 'Notes et pièces', ('notes', 'note_', 'fichiers', 'pieces', 'exhibit', 'bibliotheque', 'documents', 'attachment', 'livrable', 'deliverable')),
    ('agenda', 'Agenda et tâches', ('agenda', 'calendar', 'task', 'tache', 'deck530', 'rappel', 'echeance', 'deadline', 'jalons', 'audience', 'hearing')),
    ('contacts', 'Contacts et CRM', ('contact', 'crm', 'companies', 'coordonnees', 'client', 'associations', 'fiche_profils')),
    ('courriels', 'Courriels analysés et résumés', ('mail', 'courriel', 'gmail', 'message', 'inbox', 'draft', 'brouillon', 'envoi', 'boite', 'thread', 'report', 'd59_')),
    ('dossiers', 'Dossiers (parties, correspondants, fiche)', ('d51_', 'dossier', 'fiche', 'matter', 'case_', 'conflict', 'contentieux', 'parties', 'party')),
    ('comptes', 'Comptes d’utilisateurs', ('users', 'comptes', 'accounts', 'membres', 'identite')),
)
LIBELLES = dict((m[0], m[1]) for m in MODULES)
LIBELLES.update({'autres': 'Autres données', 'reglages': 'Réglages', 'fichiers': 'Fichiers du serveur'})
FICHIERS_MODULE = (('reports', 'courriels'), ('reunions', 'reunions'), ('notes', 'notes'), ('memoire', 'agent'), ('missions', 'agent'))
HORS_AXIORHUB = (
    ('Messagerie du cabinet', 'Les courriels eux-mêmes restent dans la messagerie : recherchez la personne dans le webmail (expéditeur, '
     'destinataire, texte), puis exportez ou supprimez les messages depuis la messagerie.'),
    ('Nextcloud ou stockage des documents', 'Les pièces et documents des dossiers restent dans le stockage du cabinet : recherchez la personne dans '
     'Nextcloud (Fichiers) ; les pièces d’un dossier relèvent de l’obligation de conservation de l’avocat.'),
    ('Open WebUI', 'Les conversations sont gardées par Open WebUI : son administrateur peut les supprimer ou supprimer le compte de la personne '
     '(Panneau d’administration › Utilisateurs). AxiorHub ne garde que les liens et copies listés ci-dessus.'),
    ('Ordalie', 'L’historique des demandes est gardé par Ordalie : à consulter et supprimer depuis le compte Ordalie du cabinet.'),
    ('Haiku et Hector AI', 'L’historique des demandes est gardé par ces services : à consulter et supprimer depuis le compte du cabinet.'),
    ('Comptes Google et Microsoft reliés', 'Courriels, agendas et fichiers synchronisés restent dans ces comptes : à traiter depuis Gmail, Google '
     'Agenda, Drive, Outlook ou OneDrive.'),
    ('Sauvegardes et exports', 'Les sauvegardes et exports antérieurs contiennent encore les données jusqu’à leur remplacement : à traiter selon la '
     'durée de conservation des sauvegardes (Paramètres › Confort et maintenance).'),
    ('Fournisseurs d’IA externes', 'Les envois sont pseudonymisés ; leur liste (sans contenu) est dans « Envois vers l’extérieur ». Une demande peut '
     'être adressée au fournisseur selon sa politique.'),
)
MESSAGES = {'role_insuffisant': 'Réservé à l’administrateur du cabinet.', 'introuvable': 'Opération inconnue.',
            'termes_requis': 'Indiquez au moins un terme de recherche (3 caractères au moins).',
            'trop_de_termes': 'Cinq termes au plus.', 'terme_trop_long': 'Terme trop long (120 caractères au plus).',
            'action_inconnue': 'Action inconnue.', 'modules_requis': 'Choisissez au moins un module.',
            'trop_de_resultats': 'Trop de résultats pour une action sûre : affinez la recherche (termes plus précis).',
            'apercu_requis': 'Aperçu périmé ou absent : refaites l’aperçu avant de confirmer.',
            'plan_modifie': 'Les données ont changé depuis l’aperçu : refaites l’aperçu avant de confirmer.',
            'confirmation_requise': 'Confirmation incomplète : tapez le mot demandé et cochez les cases de confirmation.',
            'integrite': 'Contrôle d’intégrité en échec : rien n’a été modifié.', 'export_introuvable': 'Export introuvable.',
            'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.', 'json_invalide': 'Requête invalide.',
            'json_requis': 'Requête invalide.', 'rien_a_faire': 'Rien à supprimer ni à anonymiser pour ces modules.'}
STATUTS = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'export_introuvable': '404 Not Found',
           'origine_ou_csrf_refuse': '403 Forbidden', 'plan_modifie': '409 Conflict', 'apercu_requis': '409 Conflict'}
from .fils134 import MESSAGES as _FILS134; MESSAGES.update(_FILS134); STATUTS.update(dict.fromkeys(_FILS134, '503 Service Unavailable'))   # 5.6.134


# ------------------------------------------------------------------------------------------------ termes
def termes(brut):
    """Termes saisis (un par ligne ou séparés par « ; ») → liste de termes ; un numéro de téléphone donne aussi ses écritures usuelles."""
    if isinstance(brut, (list, tuple)):
        parts = [str(x) for x in brut]
    else:
        parts = re.split(r'[\n;]+', str(brut or ''))
    vus = []
    for p in parts:
        p = re.sub(r'\s+', ' ', p).strip()
        if not p:
            continue
        if len(p) > TERME_LONG:
            raise Stop('terme_trop_long')
        if len(p) >= TERME_MIN and p.lower() not in [v.lower() for v in vus]:
            vus.append(p)
    if not vus:
        raise Stop('termes_requis')
    if len(vus) > TERMES_MAX:
        raise Stop('trop_de_termes')
    return vus


def variantes(liste):
    out = []
    for t in liste:
        out.append(t)
        chiffres = re.sub(r'\D', '', t)
        if len(chiffres) >= 8 and re.fullmatch(r'[\d\s.+\-()]+', t):
            for v in (chiffres, ' '.join(re.findall(r'..?', chiffres)), '.'.join(re.findall(r'..?', chiffres))):
                if v not in out:
                    out.append(v)
            if chiffres.startswith('33') and len(chiffres) == 11:
                local = '0' + chiffres[2:]
                for v in (local, ' '.join(re.findall(r'..?', local))):
                    if v not in out:
                        out.append(v)
    return out


def groupes_de_mots(liste):
    """Termes de plusieurs mots (« Jeanne DURAND ») : leurs mots, cherchés aussi séparément dans une même ligne (prénom et nom rangés dans
    deux colonnes d'une fiche de contact)."""
    out = []
    for t in liste:
        mots = [m for m in re.split(r'\s+', t) if len(m) >= 2]
        if 2 <= len(mots) <= 4 and not re.fullmatch(r'[\d\s.+\-()]+', t):
            out.append(mots)
    return out


def _empreinte_termes(liste):
    return hashlib.sha256('\n'.join(sorted(x.lower() for x in liste)).encode('utf-8')).hexdigest()


def pseudonyme(desk, liste):
    """Pseudonyme stable de la personne : même premier terme → même pseudonyme (sel propre au cabinet, jamais affiché)."""
    sel = desk.settings('personnes56113:sel', None)
    if not sel:
        sel = secrets.token_hex(16)
        desk.setting('personnes56113:sel', sel)
    base = re.sub(r'\s+', ' ', str(liste[0]).strip().lower())
    return PREFIXE_PSEUDO + hmac.new(sel.encode(), base.encode('utf-8'), hashlib.sha256).hexdigest()[:6].upper()


# ------------------------------------------------------------------------------------------------ bases et tables
POSTGRESQL = 'discussions_postgresql'


def _bases(desk):
    """Bases SQLite du dossier d'état (racine) : ``desk.sqlite3`` d'abord. Toujours ouvertes par ``sqlite3.connect``."""
    racine = Path(str(desk.c['state_dir']))
    out = [('desk', racine / 'desk.sqlite3')]
    for p in sorted(racine.glob('*.sqlite3')):
        if p.name != 'desk.sqlite3' and p.is_file():
            out.append((p.stem, p))
    return out + _discussions(desk)


def _discussions(desk):
    """5.6.134 : discussions rangées dans PostgreSQL : une base de plus. PostgreSQL muet : la demande est refusée, jamais servie en partie."""
    from .fils134 import en_postgresql
    return [(POSTGRESQL, desk)] if en_postgresql(desk) else []


def _ouvrir(chemin):
    if not isinstance(chemin, Path):
        from .migration_fils134 import en_memoire
        return en_memoire(chemin)
    db = sqlite3.connect(str(chemin), timeout=10)
    db.row_factory = sqlite3.Row
    return db


def module_de(table):
    t = table.lower()
    if t == 'settings':
        return 'reglages'
    for ident, _l, motifs in MODULES:
        if any(m in t for m in motifs):
            return ident
    return 'autres'


TEXTE = re.compile(r'(TEXT|CHAR|CLOB|JSON)', re.I)
OMBRES = ('_data', '_idx', '_content', '_docsize', '_config')


def _tables(db):
    """[(table, colonnes texte, clé, colonne dossier, virtuelle)] ; tables fantômes FTS et FTS à contenu externe écartées (elles suivent leur
    table d'origine, reconstruite après une modification)."""
    lignes = db.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    virtuelles = {r['name'] for r in lignes if (r['sql'] or '').upper().startswith('CREATE VIRTUAL')}
    out = []
    for r in lignes:
        nom, sql = r['name'], r['sql'] or ''
        if nom in EXCLUES or any(nom == v + s for v in virtuelles for s in OMBRES):
            continue
        virtuelle = nom in virtuelles
        if virtuelle and ('content=' in sql.replace(' ', '').lower() or 'fts5' not in sql.lower()):
            continue
        try:
            infos = db.execute('PRAGMA table_info("%s")' % nom.replace('"', '""')).fetchall()
        except sqlite3.Error:
            continue
        colonnes = [i['name'] for i in infos if virtuelle or not i['type'] or TEXTE.search(i['type'] or '')]
        if not colonnes:
            continue
        sans_rowid = 'WITHOUT ROWID' in sql.upper()
        cle = [i['name'] for i in sorted(infos, key=lambda x: x['pk']) if i['pk']] if sans_rowid else ['rowid']
        if not cle:
            continue
        noms = {i['name'] for i in infos}
        dossier = next((c for c in COLONNES_DOSSIER if c in noms), '')
        out.append((nom, colonnes, cle, dossier, virtuelle))
    return out


def _q(nom):
    return '"%s"' % str(nom).replace('"', '""')


def _like(t):
    return '%' + t.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


def _extrait(valeur, liste):
    texte = re.sub(r'\s+', ' ', str(valeur or ''))
    bas = texte.lower()
    pos = min([p for p in (bas.find(t.lower()) for t in liste) if p >= 0] or [0])
    debut = max(0, pos - 60)
    morceau = texte[debut:debut + EXTRAIT_LONG]
    return ('…' if debut else '') + morceau + ('…' if debut + EXTRAIT_LONG < len(texte) else '')


def _reserves(desk):
    try:
        from .membres5650 import load
        return set((load(desk.c['state_dir']).get('reserves') or {}).keys())
    except Exception:   # noqa: BLE001
        return set()


# ------------------------------------------------------------------------------------------------ recherche
def rechercher(desk, liste, modules=None, complet=False):
    """{modules: {id: {libelle, lignes: [...], fichiers: [...], nombre}}, partiel, reserves_vus}. ``complet`` : toutes les lignes trouvées
    (aperçu, export, exécution), sinon des extraits seulement. Jamais plus de ``TOTAL_MAX`` lignes ni ``DUREE_MAX`` secondes."""
    vs = variantes(liste)
    groupes = groupes_de_mots(liste)
    debut, total, partiel = time.monotonic(), 0, False
    reserves = _reserves(desk)
    res = {}
    vus_reserves = 0

    def case(mod):
        return res.setdefault(mod, {'libelle': LIBELLES.get(mod, mod), 'lignes': [], 'fichiers': [], 'nombre': 0})
    for base, chemin in _bases(desk):
        if partiel:
            break
        try:
            db = _ouvrir(chemin)
        except sqlite3.Error:
            continue
        try:
            for table, colonnes, cle, dossier, virtuelle in _tables(db):
                mod = module_de(table)
                if modules and mod not in modules:
                    continue
                if time.monotonic() - debut > DUREE_MAX or total >= TOTAL_MAX:
                    partiel = True
                    break
                une = 'CAST(%s AS TEXT) LIKE ? ESCAPE \'\\\''
                conditions = ' OR '.join(une % _q(c) for c in colonnes for _ in vs)
                params = [_like(v) for _c in colonnes for v in vs]
                for mots in groupes:   # tous les mots du terme dans la même ligne, chacun dans une colonne quelconque
                    conditions += ' OR (' + ' AND '.join('(' + ' OR '.join(une % _q(c) for c in colonnes) + ')' for _m in mots) + ')'
                    params += [_like(m) for m in mots for _c in colonnes]
                sql = 'SELECT %s* FROM %s WHERE %s LIMIT %d' % ('rowid AS "_k", ' if cle == ['rowid'] else '', _q(table), conditions,
                                                                min(PAR_TABLE, TOTAL_MAX - total) + 1)
                try:
                    lignes = db.execute(sql, params).fetchall()
                except sqlite3.Error:
                    continue
                if len(lignes) > PAR_TABLE:
                    partiel = True
                    lignes = lignes[:PAR_TABLE]
                for r in lignes:
                    d = dict(r)
                    k = [d.get('_k')] if cle == ['rowid'] else [d.get(c) for c in cle]
                    tous = vs + [m for g in groupes for m in g]
                    col = next((c for c in colonnes if any(v.lower() in str(d.get(c) or '').lower() for v in tous)), colonnes[0])
                    matter = str(d.get(dossier) or '') if dossier else ''
                    reserve = bool(matter and matter in reserves)
                    vus_reserves += int(reserve)
                    ligne = {'base': base, 'table': table, 'cle': k, 'cle_colonnes': cle, 'colonne': col, 'dossier': matter, 'reserve': reserve,
                             'extrait': _extrait(d.get(col), vs), 'virtuelle': virtuelle}
                    if complet:
                        ligne['valeurs'] = {c: (v if not isinstance(v, (bytes, bytearray)) else {'octets': len(v)}) for c, v in d.items() if c != '_k'}
                    case(mod)['lignes'].append(ligne)
                    total += 1
        finally:
            db.close()
    if not partiel:
        for chemin, rel in _fichiers(desk):
            if time.monotonic() - debut > DUREE_MAX:
                partiel = True
                break
            try:
                texte = chemin.read_text(encoding='utf-8', errors='replace')
            except OSError:
                continue
            bas = texte.lower()
            if not any(v.lower() in bas for v in vs):
                continue
            mod = next((m for d, m in FICHIERS_MODULE if rel.split('/')[0] == d), 'fichiers')
            if modules and mod not in modules:
                continue
            case(mod)['fichiers'].append({'chemin': rel, 'extrait': _extrait(texte, vs), 'taille': len(texte.encode('utf-8'))})
    for m in res.values():
        m['nombre'] = len(m['lignes']) + len(m['fichiers'])
    return {'modules': res, 'partiel': partiel, 'reserves_vus': vus_reserves}


def _fichiers(desk):
    racine = Path(str(desk.c['state_dir']))
    n = 0
    for dossier, sous, noms in os.walk(racine):
        sous[:] = [s for s in sorted(sous) if s.lower() not in DOSSIERS_EXCLUS and not s.startswith('.')]
        for nom in sorted(noms):
            p = Path(dossier) / nom
            if p.suffix.lower() not in EXTENSIONS or p.is_symlink():
                continue
            try:
                if p.stat().st_size > FICHIER_MAX:
                    continue
            except OSError:
                continue
            n += 1
            if n > FICHIERS_MAX:
                return
            yield p, p.relative_to(racine).as_posix()


# ------------------------------------------------------------------------------------------------ journal des demandes (sans contenu)
def _journal(desk, type_, par, modules, resultat, statut='fait'):
    desk.db.execute(SCHEMA)
    desk.db.execute('INSERT INTO personnes56113_demandes(at,type,par,modules,resultat,statut) VALUES(?,?,?,?,?,?)',
                    (datetime.now(timezone.utc).isoformat(timespec='seconds'), type_, str(par)[:120], json.dumps(sorted(modules or [])),
                     json.dumps(resultat, ensure_ascii=False, sort_keys=True), statut))
    desk.db.commit()


def journal(desk, limite=100):
    desk.db.execute(SCHEMA)
    return [dict(r) for r in desk.db.execute('SELECT * FROM personnes56113_demandes ORDER BY id DESC LIMIT ?', (int(limite),))]


def _comptes(res):
    return {m: v['nombre'] for m, v in res['modules'].items()}


# ------------------------------------------------------------------------------------------------ actions : recherche, export
def chercher(desk, qui, data):
    liste = termes(data.get('termes'))
    module = str(data.get('module') or '')
    page = max(1, int(data.get('page') or 1)) if str(data.get('page') or '1').isdigit() else 1
    res = rechercher(desk, liste, {module} if module else None)
    if res['reserves_vus']:
        desk.audit('personnes56113_acces_dossier_reserve', {'par': qui[0], 'lignes': res['reserves_vus']})
    _journal(desk, 'recherche', qui[0], list(res['modules']), _comptes(res), 'partiel' if res['partiel'] else 'fait')
    out = {}
    for mod, v in sorted(res['modules'].items(), key=lambda x: x[0]):
        elements = [{'type': 'ligne', 'table': l['table'], 'base': l['base'], 'dossier': l['dossier'], 'reserve': l['reserve'], 'extrait': l['extrait']}
                    for l in v['lignes']] + [{'type': 'fichier', 'chemin': f['chemin'], 'extrait': f['extrait']} for f in v['fichiers']]
        n = len(elements)
        p = page if module == mod else 1
        out[mod] = {'libelle': v['libelle'], 'nombre': n, 'page': p, 'pages': max(1, (n + EXTRAITS - 1) // EXTRAITS),
                    'elements': elements[(p - 1) * EXTRAITS:p * EXTRAITS]}
    return {'modules': out, 'partiel': res['partiel'], 'hors_axiorhub': [{'lieu': a, 'marche': b} for a, b in HORS_AXIORHUB],
            'message': '%d module(s) concerné(s).' % len(out) if out else 'Aucune donnée trouvée pour ces termes dans AxiorHub.'}


def _dossier_exports(desk):
    p = Path(str(desk.c['state_dir'])) / 'exports' / 'personnes56113'
    p.mkdir(parents=True, exist_ok=True)
    return p


def exporter(desk, qui, data):
    liste = termes(data.get('termes'))
    modules = set(data.get('modules') or []) or None
    res = rechercher(desk, liste, modules, complet=True)
    if res['reserves_vus']:
        desk.audit('personnes56113_acces_dossier_reserve', {'par': qui[0], 'lignes': res['reserves_vus'], 'export': True})
    quand = datetime.now(timezone.utc)
    ident = quand.strftime('%Y%m%d-%H%M%S') + '-' + secrets.token_hex(4)
    racine = Path(str(desk.c['state_dir']))
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        manifeste = {'genere_le': quand.isoformat(timespec='seconds'), 'logiciel': 'AxiorHub Pilote',
                     'objet': 'Données d’une personne (droit d’accès et de portabilité)', 'partiel': res['partiel'],
                     'modules': {m: {'libelle': v['libelle'], 'lignes': len(v['lignes']), 'fichiers': len(v['fichiers'])} for m, v in res['modules'].items()},
                     'a_traiter_aussi': [{'lieu': a, 'marche': b} for a, b in HORS_AXIORHUB]}
        z.writestr('manifeste.json', json.dumps(manifeste, ensure_ascii=False, indent=1, default=str))
        for m, v in sorted(res['modules'].items()):
            z.writestr('modules/%s.json' % m, json.dumps([{k: l[k] for k in ('base', 'table', 'dossier', 'valeurs')} for l in v['lignes']],
                                                         ensure_ascii=False, indent=1, default=str))
            for f in v['fichiers']:
                try:
                    z.write(racine / f['chemin'], 'fichiers/%s/%s' % (m, f['chemin']))
                except OSError:
                    pass
    nom = 'donnees-personne-%s.zip' % ident
    chemin = _dossier_exports(desk) / nom
    tmp = chemin.with_suffix('.tmp')
    tmp.write_bytes(tampon.getvalue())
    os.replace(tmp, chemin)
    _journal(desk, 'export', qui[0], list(res['modules']), _comptes(res), 'partiel' if res['partiel'] else 'fait')
    return {'id': ident, 'taille': len(tampon.getvalue()), 'partiel': res['partiel'],
            'url': 'm56113/personnes/telecharger?id=' + ident, 'message': 'Export prêt : téléchargez l’archive.'}


def telecharger(desk, ident):
    if not re.fullmatch(r'\d{8}-\d{6}-[0-9a-f]{8}', str(ident or '')):
        raise Stop('export_introuvable')
    chemin = _dossier_exports(desk) / ('donnees-personne-%s.zip' % ident)
    if not chemin.is_file():
        raise Stop('export_introuvable')
    return chemin.read_bytes(), chemin.name


# ------------------------------------------------------------------------------------------------ effacer, anonymiser : aperçu puis exécution
def _referencees(db):
    """Tables dont d'autres tables dépendent (clés étrangères déclarées)."""
    out = set()
    for (nom,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        try:
            for fk in db.execute('PRAGMA foreign_key_list(%s)' % _q(nom)):
                out.add(fk['table'])
        except sqlite3.Error:
            pass
    return out


def _mode(action, mod, ligne, referencees, inclure_dossiers):
    table = ligne['table']
    if mod == 'journaux' and ('audit' in table.lower()):
        return 'conserve', 'Journal d’audit : traçabilité (chaîne d’empreintes) ; jamais modifié'
    if mod == 'comptes':
        return 'conserve', 'Compte d’utilisateur : à traiter dans Paramètres › Cabinet, comptes'
    if table.startswith('fideicommis56120_'):   # 5.6.120 (lot QC) : écritures chaînées, jamais modifiées ; conservation de 7 ans (B-1, r 5, art. 31-32)
        return 'conserve', 'Relevé du fidéicommis : registre conservé 7 ans (règlement B-1, r 5, art. 31 et 32) ; jamais modifié'
    if action == 'anonymiser':
        return 'anonymise', ''
    if (ligne['dossier'] or mod == 'dossiers') and not inclure_dossiers:
        return 'anonymise', 'Élément d’un dossier : anonymisé (obligation de conservation de l’avocat) ; effacement seulement sur choix exprès'
    if table in referencees or table in PROTEGEES:
        return 'anonymise', 'D’autres données en dépendent : anonymisé pour garder la base cohérente'
    return 'supprime', ''


def _plan(desk, liste, modules, action, inclure_dossiers):
    res = rechercher(desk, liste, modules, complet=True)
    if res['partiel']:
        raise Stop('trop_de_resultats')
    referencees = {}
    for base, chemin in _bases(desk):
        try:
            db = _ouvrir(chemin)
            try:
                referencees[base] = _referencees(db) | ({'assistant_groups109'} if base == POSTGRESQL else set())
            finally:
                db.close()
        except sqlite3.Error:
            referencees[base] = set()
    plan, operations = [], []
    for mod in sorted(res['modules']):
        v = res['modules'][mod]
        groupes = {}
        for l in v['lignes']:
            mode, motif = _mode(action, mod, l, referencees.get(l['base'], set()), inclure_dossiers)
            g = groupes.setdefault((l['base'], l['table'], mode, motif), {'base': l['base'], 'table': l['table'], 'mode': mode, 'motif': motif,
                                                                         'lignes': 0, 'dossiers': 0})
            g['lignes'] += 1
            g['dossiers'] += int(bool(l['dossier']))
            operations.append((mod, l, mode))
        for f in v['fichiers']:
            operations.append((mod, {'fichier': f['chemin']}, 'anonymise'))
        plan.append({'module': mod, 'libelle': v['libelle'], 'operations': sorted(groupes.values(), key=lambda g: (g['base'], g['table'], g['mode'])),
                     'fichiers': len(v['fichiers'])})
    empreinte = hashlib.sha256(json.dumps([(m, l.get('base'), l.get('table'), l.get('cle'), l.get('fichier'), mode, hashlib.sha256(json.dumps(
        l.get('valeurs'), sort_keys=True, default=str).encode()).hexdigest() if 'valeurs' in l else '') for m, l, mode in operations],
        default=str).encode()).hexdigest()
    return plan, operations, empreinte


def apercu(desk, qui, data):
    """Ce qui serait supprimé ou anonymisé, module par module ; RIEN n'est modifié. Rend un jeton à présenter pour l'exécution."""
    action = str(data.get('action') or '')
    if action not in CONFIRMATIONS:
        raise Stop('action_inconnue')
    liste = termes(data.get('termes'))
    modules = {str(m) for m in (data.get('modules') or []) if str(m)}
    if not modules:
        raise Stop('modules_requis')
    inclure = data.get('inclure_dossiers') is True
    plan, operations, empreinte = _plan(desk, liste, modules, action, inclure)
    if not any(mode != 'conserve' for _m, _l, mode in operations):
        raise Stop('rien_a_faire')
    jeton = secrets.token_urlsafe(18)
    desk.setting('personnes56113:apercu:' + qui[0], {'jeton': jeton, 'empreinte': empreinte, 'termes': _empreinte_termes(liste), 'action': action,
                                                    'modules': sorted(modules), 'inclure_dossiers': inclure, 't': time.time()})
    dossiers = sum(g['dossiers'] for p in plan for g in p['operations'] if g['mode'] != 'conserve')
    _journal(desk, 'apercu_' + action, qui[0], modules, {p['module']: {g['mode']: g['lignes'] for g in p['operations']} for p in plan}, 'apercu')
    return {'jeton': jeton, 'action': action, 'plan': plan, 'elements_de_dossier': dossiers, 'mot': CONFIRMATIONS[action],
            'pseudonyme': pseudonyme(desk, liste),
            'avertissement': ('Opération irréversible : les lignes supprimées ne pourront pas être rétablies, les occurrences anonymisées ne pourront '
                              'pas être retrouvées.' + (' Des éléments de dossier sont concernés : l’avocat peut avoir une obligation de conservation '
                                                        '(dossier, pièces, correspondances) ; préférez l’anonymisation.' if dossiers else ''))}


def executer(desk, qui, data):
    """Exécution de l'aperçu présenté, à la demande expresse de l'administrateur ; jamais autrement."""
    action = str(data.get('action') or '')
    if action not in CONFIRMATIONS:
        raise Stop('action_inconnue')
    liste = termes(data.get('termes'))
    memo = desk.settings('personnes56113:apercu:' + qui[0], None) or {}
    if (not memo or not hmac.compare_digest(str(memo.get('jeton') or ''), str(data.get('jeton') or '')) or memo.get('action') != action
            or memo.get('termes') != _empreinte_termes(liste) or time.time() - float(memo.get('t') or 0) > PLAN_DUREE):
        raise Stop('apercu_requis')
    if str(data.get('confirmation') or '').strip().upper() != CONFIRMATIONS[action] or data.get('irreversible') is not True:
        raise Stop('confirmation_requise')
    modules = set(memo['modules'])
    plan, operations, empreinte = _plan(desk, liste, modules, action, memo['inclure_dossiers'])
    if empreinte != memo['empreinte']:
        raise Stop('plan_modifie')
    if any(l.get('dossier') or m == 'dossiers' for m, l, mode in operations if mode != 'conserve') and data.get('conservation_lue') is not True:
        raise Stop('confirmation_requise')
    pseudo = pseudonyme(desk, liste)
    vs = sorted(variantes(liste), key=len, reverse=True)
    motif_fichier = re.compile('|'.join(re.escape(v) for v in vs), re.I)
    # lignes : termes entiers, puis mots d'un nom rangés séparément (mot entier seulement) ; fichiers : termes entiers seulement
    mots = sorted({m for g in groupes_de_mots(liste) for m in g if len(m) >= 3}, key=len, reverse=True)
    motif = re.compile('|'.join([re.escape(v) for v in vs] + [r'(?<!\w)' + re.escape(m) + r'(?!\w)' for m in mots]), re.I)
    bilan = {}
    par_base = {}
    for m, l, mode in operations:
        if mode == 'conserve':
            bilan.setdefault(m, {}).setdefault('conserve', 0)
            bilan[m]['conserve'] += 1
            continue
        if 'fichier' in l:
            continue
        par_base.setdefault(l['base'], []).append((m, l, mode))
    chemins = dict(_bases(desk))
    connexions = {}
    try:
        for base, ops in par_base.items():
            if base == POSTGRESQL:
                from .fils134 import ouvrir
                db = ouvrir(desk)
            else:
                db = _ouvrir(chemins[base])
            connexions[base] = db
            db.execute('BEGIN IMMEDIATE')
            if base == 'desk':                           # l'ancienne copie des discussions, gardée dans la base intégrée, est nettoyée aussi
                from .migration_fils134 import garde_levee
                garder = garde_levee(db)
            fts = set()
            for m, l, mode in ops:
                table = l['table']
                where, params = _ou(l)
                if mode == 'supprime':
                    n = db.execute('DELETE FROM %s WHERE %s' % (_q(table), where), params).rowcount
                else:
                    valeurs = l.get('valeurs') or {}
                    changes = {c: motif.sub(pseudo, v) for c, v in valeurs.items() if isinstance(v, str) and motif.search(v)}
                    n = 0
                    if changes:
                        n = db.execute('UPDATE %s SET %s WHERE %s' % (_q(table), ', '.join('%s=?' % _q(c) for c in changes), where),
                                       list(changes.values()) + params).rowcount
                bilan.setdefault(m, {}).setdefault(mode, 0)
                bilan[m][mode] += n
                fts.add(table)
            if base == 'desk':
                garder()
            if base == POSTGRESQL:
                continue
            for (nom, sql) in db.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND sql LIKE 'CREATE VIRTUAL%'").fetchall():
                contenu = re.search(r"content\s*=\s*'([^']+)'", sql or '', re.I)
                if contenu and contenu.group(1) in fts:
                    db.execute('INSERT INTO %s(%s) VALUES(\'rebuild\')' % (_q(nom), _q(nom)))   # index plein texte à contenu externe reconstruit
            if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise Stop('integrite')
        for base in sorted(connexions, key=lambda b: b != POSTGRESQL):      # la base distante d'abord : si elle refuse, rien n'est validé
            connexions[base].commit()
    except BaseException:
        for db in connexions.values():
            try:
                db.rollback()
            except sqlite3.Error:
                pass
        _journal(desk, action, qui[0], modules, {'erreur': 'annule'}, 'echec')
        raise
    finally:
        for db in connexions.values():
            db.close()
    racine = Path(str(desk.c['state_dir']))
    for m, l, mode in operations:
        if 'fichier' not in l:
            continue
        p = racine / l['fichier']
        try:
            texte = p.read_text(encoding='utf-8', errors='replace')
            neuf = motif_fichier.sub(pseudo, texte)
            if neuf != texte:
                tmp = p.with_name(p.name + '.anon113')
                tmp.write_text(neuf, encoding='utf-8')
                os.replace(tmp, p)
                bilan.setdefault(m, {}).setdefault('fichiers_anonymises', 0)
                bilan[m]['fichiers_anonymises'] += 1
        except OSError:
            bilan.setdefault(m, {}).setdefault('fichiers_en_echec', 0)
            bilan[m]['fichiers_en_echec'] += 1
    desk.setting('personnes56113:apercu:' + qui[0], None)
    _journal(desk, action, qui[0], modules, bilan)
    desk.audit('personnes56113_' + action, {'par': qui[0], 'modules': sorted(modules)})
    return {'bilan': bilan, 'pseudonyme': pseudo,
            'message': ('Effacement fait, à votre demande.' if action == 'effacer' else 'Anonymisation faite, à votre demande.') +
                       ' Pensez aussi aux données hors d’AxiorHub (liste sous les résultats).'}


def _ou(l):
    """Condition qui désigne exactement la ligne trouvée (rowid, ou clé primaire d'une table sans rowid)."""
    return ' AND '.join(('rowid=?' if c == 'rowid' else '%s IS ?' % _q(c)) for c in l['cle_colonnes']), list(l['cle'])


# ------------------------------------------------------------------------------------------------ page
def page_html(desk, auth, prefix, env, args):
    from .web567 import actor
    if actor(env)[1] != 'administrateur':
        raise Stop('role_insuffisant')
    choix = ''.join('<label class="p113-module"><input type="checkbox" name="modules" value="%s"> %s</label>' % (e(i, quote=True), e(l))
                    for i, l in sorted(LIBELLES.items(), key=lambda x: x[1]))
    hors = ''.join('<li><strong>%s</strong><br><span>%s</span></li>' % (e(a), e(b)) for a, b in HORS_AXIORHUB)
    return ('<section class="p113" data-p113 aria-labelledby="p113-titre"><h1 id="p113-titre">Données d’une personne</h1>'
            '<p>Droits des personnes (accès, rectification, effacement, portabilité) : retrouvez ce qu’AxiorHub garde sur une personne, '
            'exportez-le, ou effacez-le ou anonymisez-le. Rien n’est supprimé ni anonymisé sans votre demande expresse, après un aperçu qui dit '
            'précisément ce qui sera fait. Chaque demande est inscrite au journal, sans les termes cherchés ni le contenu.</p>'
            '<form class="p113-recherche" data-p113-recherche><label>Personne : nom, adresse, téléphone ou référence (un terme par ligne, cinq au plus)'
            '<textarea name="termes" rows="3" maxlength="700" autocomplete="off" spellcheck="false"></textarea></label>'
            '<button class="ax-btn" type="submit">Rechercher</button></form>'
            '<p class="p113-statut" role="status" aria-live="polite" data-p113-statut></p>'
            '<div class="p113-resultats" data-p113-resultats></div>'
            '<section class="p113-actions" data-p113-actions hidden><h2>Exporter, effacer ou anonymiser</h2>'
            '<fieldset><legend>Modules concernés</legend><div class="m50-checks">%s</div></fieldset>'
            '<label class="m50-check"><input type="checkbox" name="inclure_dossiers"> Effacer aussi les éléments de dossier (sinon ils sont anonymisés)</label>'
            '<p><button class="ax-btn ghost" type="button" data-p113-exporter>Exporter (archive ZIP)</button> '
            '<button class="ax-btn ghost" type="button" data-p113-apercu="anonymiser">Aperçu de l’anonymisation</button> '
            '<button class="ax-btn warn" type="button" data-p113-apercu="effacer">Aperçu de l’effacement</button></p>'
            '<div class="p113-plan" data-p113-plan></div></section>'
            '<section class="p113-hors"><h2>À traiter aussi hors d’AxiorHub</h2><ul>%s</ul></section>'
            '<link rel="stylesheet" href="%s/static/v56113-personnes.css"><script defer src="%s/static/v56113-personnes.js"></script></section>') % (
                choix, hors, e(prefix, quote=True), e(prefix, quote=True))


def carte_html(desk, prefix):
    """Carte courte pour la rubrique « Données et conservation » (point d'extension ``donnees_extensions56113``)."""
    n = len(journal(desk, 1000))
    return ('<section class="ax-card" id="p113-carte"><h2>Données d’une personne</h2><p>Retrouver, exporter, effacer ou anonymiser les données '
            'd’une personne (droits d’accès, de rectification, d’effacement et de portabilité), sur demande expresse seulement. %d demande(s) au '
            'journal.</p><p><a class="ax-btn ghost" href="%s">Ouvrir « Données d’une personne »</a></p></section>') % (
                n, e(prefix + '/donnees-personne', quote=True))


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    return role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out
    from .web567 import actor
    owner, role = actor(env)
    route = name[len('m56113/personnes/'):].split('?', 1)[0]
    try:
        if role != 'administrateur':
            raise Stop('role_insuffisant')
        qui = (owner, role)
        if method == 'GET' and route == 'telecharger':
            corps, nom = telecharger(desk, args.get('id'))
            _journal(desk, 'telechargement', owner, [], {'octets': len(corps)})
            return {'status': '200 OK', 'kind': 'application/zip', 'body': corps,
                    'headers': [('Content-Disposition', 'attachment; filename="%s"' % nom), ('Cache-Control', 'no-store')]}
        if method == 'GET' and route == 'journal':
            return json_out({'demandes': journal(desk)})
        if method != 'POST':
            raise Stop('introuvable')
        if int(env.get('CONTENT_LENGTH') or 0) > 20_000:
            raise Stop('json_invalide')
        data = check_post(env, auth) or {}
        fonctions = {'rechercher': chercher, 'exporter': exporter, 'apercu': apercu, 'executer': executer}
        if route not in fonctions:
            raise Stop('introuvable')
        out = json_out(fonctions[route](desk, qui, data))
        out.setdefault('headers', []).append(('Cache-Control', 'no-store'))
        return out
    except Stop as ex:
        code = str(ex).split(':')[0]
        return json_out({'error': code, 'message': MESSAGES.get(code, code.replace('_', ' '))}, STATUTS.get(code, '400 Bad Request'))

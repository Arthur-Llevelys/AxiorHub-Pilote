"""5.6.122 (lot HV, HV2) : reprise après une nouvelle pièce — carte « Reprise après une nouvelle pièce » dans « À décider ».

Document « Harvey » de l'avocat (2026-12-14) et décisions du 2026-12-15 : quand une pièce arrive, le logiciel prépare la reprise du
dossier ; l'avocat vérifie, modifie et valide. Aucune IA n'est requise : tout est déterministe et reste utilisable IA en pause.

- **Déclenchement** (``signaler``) : à l'enregistrement d'une pièce vérifiée (``delta56100.reception`` : classement ou surveillance), pour
  tout dossier ; production du cabinet exclue (projet, note de recherche, saisie). Une reprise par contenu et par dossier : le même fichier
  renommé ou redéposé retrouve la même reprise. La mesure est un travail sans modèle (``reprise56122``, dans ``DETERMINISTIC``).
- **Rattacher** : dossier, partie (émetteur relevé, sinon « à préciser »), version (même source, autre contenu), doublon (même empreinte
  sous un autre nom), registre des pièces (déjà au bordereau sous un numéro). L'avocat confirme ou corrige (``rattacher``).
- **Sélectionner** : droit applicable, juridiction, date utile, mission, confidentialité, chacun avec sa source ; puis les outils retenus
  ET écartés, chacun avec sa raison.
- **Mesurer l'effet** (``mesurer``) : documents Word du cabinet dans le dossier (documents produits, projets) ; passages liés à la pièce
  (citée par son numéro ou son intitulé), aux faits (date ou montant que la pièce mentionne ; valeur disparue d'une nouvelle version) et
  aux calculs (total dont une ligne est touchée) → « à revoir », avec la raison. Les dépôts sont distingués des communications et des transmissions déclarées.
- **Conserver** : trois textes par passage — projet de départ (première version connue du document), version de l'avocat (fichier
  actuel), proposition (seulement quand elle se calcule). Une phrase écrite ou modifiée par l'avocat est « validée » : elle reste à
  l'identique, et une proposition qui la touche est un conflit à trancher. Projet de départ inconnu : toute phrase est tenue pour validée.
- **Valider** : quatre sorties séparées — acte (propositions de la vue scindée : révision Word au clic, original intact), courriel (texte
  écrit par le code, modifiable, déposé dans les brouillons, jamais envoyé), bordereau (registre des pièces), note interne (document Word
  du dossier, jamais communiqué). L'accord est l'envoi : rien ne part ni ne s'applique sans le geste de l'avocat.

Le texte des pièces et des documents n'est jamais écrit au journal d'audit. Les libellés fixes sont séparés des données (traduction).
"""
import difflib
from email import policy as email_policy
from email.message import EmailMessage
from email.utils import format_datetime, formataddr
import hashlib
from html import escape as e
import json
from pathlib import PurePosixPath
import re
import sqlite3
import uuid

from .common import Stop, fold, load_matters
from . import suite56122 as Suite

PREFIXE = 'm56122/reprise/'
JOB = 'reprise56122'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_GET = ('vue',)
ROUTES_POST = ('prix', 'rattacher', 'mesurer', 'decider', 'appliquer', 'courriel', 'bordereau', 'note', 'terminer', 'ecarter')
CATEGORIES_EXCLUES = ('projet', 'note_recherche', 'saisie')
ETATS = {'a_mesurer': 'Mesure de l’effet en cours', 'a_decider': 'À décider', 'sans_effet': 'Sans effet sur vos documents',
         'traitee': 'Reprise terminée', 'ecartee': 'Reprise écartée'}
OUVERTS = ('a_mesurer', 'a_decider')
LIENS = (('piece', 'Pièce citée'), ('fait', 'Fait'), ('calcul', 'Calcul'))
DECISIONS = {'garder': 'Garder ma phrase', 'proposition': 'Prendre la proposition', 'modifier': 'Écrire autrement', 'rien': 'Rien à changer'}
SORTIES = (('acte', 'Acte'), ('courriel', 'Courriel'), ('bordereau', 'Bordereau'), ('note', 'Note interne'))
ETATS_SORTIE = {'preparee': 'Préparé dans la vue scindée', 'deposee': 'Déposé, à envoyer par vous', 'ajoutee': 'Ajoutée au registre',
                'note_deposee': 'Note déposée dans le dossier'}
DOCS_MAX = 20
PASSAGES_MAX = 60
TEXTE_MAX = 4000
RATIO_DEPART = 0.6
MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS rp56122_reprises(
  id TEXT PRIMARY KEY, dossier TEXT NOT NULL, version_id TEXT NOT NULL, source_id TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL,
  titre TEXT NOT NULL DEFAULT '', path TEXT NOT NULL DEFAULT '', categorie TEXT NOT NULL DEFAULT '', document_date TEXT NOT NULL DEFAULT '',
  partie TEXT NOT NULL DEFAULT '', partie_relevee INTEGER NOT NULL DEFAULT 0, numero TEXT NOT NULL DEFAULT '',
  rattachement TEXT NOT NULL DEFAULT '{}', rattachement_etat TEXT NOT NULL DEFAULT 'a_confirmer', selection TEXT NOT NULL DEFAULT '{}',
  effet TEXT NOT NULL DEFAULT '{}', etat TEXT NOT NULL DEFAULT 'a_mesurer', motif TEXT NOT NULL DEFAULT '', job_id INTEGER,
  acteur TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL, UNIQUE(dossier, sha256));
CREATE INDEX IF NOT EXISTS rp56122_reprises_etat ON rp56122_reprises(etat, updated);
CREATE TABLE IF NOT EXISTS rp56122_departs(path TEXT PRIMARY KEY, sha256 TEXT NOT NULL, textes TEXT NOT NULL, origine TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rp56122_decisions(reprise TEXT NOT NULL, passage TEXT NOT NULL, decision TEXT NOT NULL, texte TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL DEFAULT 'retenue', acteur TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(reprise, passage));
CREATE TABLE IF NOT EXISTS rp56122_sorties(reprise TEXT NOT NULL, nature TEXT NOT NULL, etat TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '',
  acteur TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(reprise, nature));
'''
EXPORT = (('dossiers', 'liens_productions_sources', 'hv56122_usages', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'reprises_nouvelle_piece', 'rp56122_reprises', 'desk.sqlite3', 'dossier'),
          ('dossiers', 'reprises_choix_avocat', 'rp56122_decisions', 'desk.sqlite3', ('reprise', 'rp56122_reprises', 'id', 'dossier')),
          ('dossiers', 'reprises_sorties', 'rp56122_sorties', 'desk.sqlite3', ('reprise', 'rp56122_reprises', 'id', 'dossier')),
          ('dossiers', 'reprises_projets_de_depart', 'rp56122_departs', 'desk.sqlite3', None))
EXPORT_EXCLUES = ()

MESSAGES = {
    'reprise_introuvable': 'Reprise introuvable.',
    'passage_introuvable': 'Passage introuvable : relancez la mesure.',
    'decision_reprise_invalide': 'Choix inconnu : gardez votre phrase, prenez la proposition, écrivez autrement ou indiquez qu’il n’y a rien à changer.',
    'proposition_absente': 'Aucune proposition calculée pour ce passage : écrivez le texte voulu.',
    'texte_requis': 'Écrivez le texte qui remplacera ce passage.',
    'conflits_a_trancher': 'Une proposition touche une phrase que vous avez validée : choisissez avant d’appliquer.',
    'rien_a_appliquer': 'Aucune modification retenue pour les documents.',
    'reprise_close': 'Cette reprise est terminée ou écartée.',
    'mesure_en_cours': 'La mesure de l’effet est en cours : réessayez dans un instant.',
    'destinataire_requis': 'Indiquez le destinataire du courriel.',
    'courriel_vide': 'Le courriel est vide.',
    'numero_piece_requis': 'Indiquez le numéro de la pièce au bordereau.',
    'cote_invalide': 'Choisissez le côté de la pièce : cabinet ou partie adverse.',
    'texte_trop_long': 'Texte trop long.',
}
# Raisons des passages (phrase fixe, traduite à l'écran ; la donnée est à part dans ``detail``)
RAISONS = {
    'piece_citee': ('piece', 'Ce passage cite la pièce.'),
    'piece_citee_version': ('piece', 'Ce passage cite la pièce, dont une nouvelle version est arrivée.'),
    'valeur_disparue': ('fait', 'La nouvelle version de la pièce ne contient plus cette valeur.'),
    'valeur_commune': ('fait', 'La pièce mentionne aussi cette valeur : à confronter.'),
    'total_touche': ('calcul', 'Ce total dépend d’un montant touché par la pièce.'),
}
RANG_RAISON = {'valeur_disparue': 0, 'total_touche': 1, 'piece_citee_version': 2, 'piece_citee': 3, 'valeur_commune': 4}

MONTANT = re.compile(r'(?<![\d,.])(\d{1,3}(?:[   .]\d{3})+|\d+)(?:,(\d{1,2}))?[   ]?(?:€|euros?\b|EUR\b)', re.I)
DATE_LONGUE = re.compile(r'\b(\d{1,2})(?:er)?[  ](%s)[  ](\d{4})\b' % '|'.join(MOIS), re.I)
DATE_COURTE = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b')
TOTAL = re.compile(r'(?i)\btotal\b')
PIECE_NUM = re.compile(r'(?i)\bpi[eè]ces?[  ]*n[°o]\.?[  ]*(\d+(?:[  ]?(?:bis|ter))?)')


def message(code):
    from .erreurs5634 import explain
    return MESSAGES.get(code) or Suite.ERREURS.get(code) or explain(code)


def schema(desk):
    desk.db.executescript(SCHEMA)


def _now(desk):
    return desk.now() if hasattr(desk, 'now') else ''


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


def _client(desk, client=None):
    if client is not None:
        return client
    from .office440 import dav_client
    return dav_client(desk)


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _phrases(texte):
    from .relecture_adverse56122 import _phrases as decoupe
    return [p for _d, _f, p in decoupe(texte)]


def _norme(texte):
    return ' '.join(str(texte or '').split())


# ---------------------------------------------------------------------------------------------------- valeurs (dates, montants)
def valeurs(texte):
    """Dates et montants d'un texte : liste de (clé, forme exacte). Clé : ('montant', centimes) ou ('date', 'AAAA-MM-JJ')."""
    out = []
    for m in MONTANT.finditer(texte or ''):
        entier = re.sub(r'[   .]', '', m.group(1))
        cents = int(entier) * 100 + (int((m.group(2) or '0').ljust(2, '0')) if m.group(2) else 0)
        out.append((('montant', cents), m.group(0)))
    for m in DATE_LONGUE.finditer(texte or ''):
        mois = [x.casefold() for x in MOIS].index(m.group(2).casefold()) + 1
        out.append((('date', '%04d-%02d-%02d' % (int(m.group(3)), mois, int(m.group(1)))), m.group(0)))
    for m in DATE_COURTE.finditer(texte or ''):
        j, mo, a = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= j <= 31 and 1 <= mo <= 12:
            out.append((('date', '%04d-%02d-%02d' % (a, mo, j)), m.group(0)))
    return out


def _cles(texte):
    return {k for k, _f in valeurs(texte)}


def _format_montant(cents, modele):
    """Montant écrit comme ``modele`` (séparateur des milliers, centimes, symbole) : la forme de l'avocat est gardée."""
    m = MONTANT.search(modele)
    sep = next((c for c in m.group(1) if c in '   .'), '')
    entier, reste = divmod(abs(int(cents)), 100)
    chiffres = '{:,}'.format(entier).replace(',', sep) if sep else str(entier)
    if m.group(2) is not None or reste:
        chiffres += ',%02d' % reste
    fin = m.end(2) if m.group(2) is not None else m.end(1)
    return ('-' if cents < 0 else '') + chiffres + modele[fin:m.end()]


def paires(ancien, nouveau):
    """Valeurs remplacées d'une version à l'autre : alignement des segments, puis, dans chaque passage changé, une valeur disparue et une
    valeur apparue du même genre forment une paire (forme exacte de la nouvelle version). Rend (disparues, paires {clé: forme nouvelle})."""
    disparues = {k for k, _f in valeurs('\n'.join(ancien))} - {k for k, _f in valeurs('\n'.join(nouveau))}
    out = {}
    sm = difflib.SequenceMatcher(a=[_norme(x) for x in ancien], b=[_norme(x) for x in nouveau], autojunk=False)
    for op, a1, a2, b1, b2 in sm.get_opcodes():
        if op != 'replace':
            continue
        avant = [(k, f) for k, f in valeurs('\n'.join(ancien[a1:a2])) if k in disparues]
        apres_cles = {k for k, _f in valeurs('\n'.join(ancien[a1:a2]))}
        apres = [(k, f) for k, f in valeurs('\n'.join(nouveau[b1:b2])) if k not in apres_cles]
        for genre in ('montant', 'date'):
            a = [x for x in avant if x[0][0] == genre]
            b = [x for x in apres if x[0][0] == genre]
            if len(a) == 1 and len(b) == 1:
                out[a[0][0]] = b[0]
    return disparues, out


# ---------------------------------------------------------------------------------------------------- rattacher
def _segments(desk, version_id):
    if not _table(desk, 'source_segments5689'):
        return []
    return [r['texte'] for r in desk.db.execute('SELECT texte FROM source_segments5689 WHERE version_id=? ORDER BY ordre', (str(version_id),))]


def _parties_connues(desk, dossier):
    vues = []
    try:
        for r in desk.db.execute("SELECT DISTINCT emetteur, piece_partie FROM source_versions5689 WHERE matter=? LIMIT 60", (dossier,)):
            vues += [r['emetteur'], r['piece_partie']]
        if _table(desk, 'contentieux_exhibits5689'):
            vues += [r['partie'] for r in desk.db.execute('SELECT DISTINCT partie FROM contentieux_exhibits5689 WHERE matter=? LIMIT 40', (dossier,))]
    except sqlite3.Error:
        pass
    return sorted({str(x).strip() for x in vues if str(x or '').strip()})[:12]


def rattachement(desk, dossier, v):
    """Version précédente (même source, autre contenu), doublons (même contenu, autre source), registre des pièces (même empreinte)."""
    out = {'version_de': None, 'doublons': [], 'registre': None, 'parties': _parties_connues(desk, dossier)}
    prec = desk.db.execute("SELECT version_id, path, piece_titre, importe_le FROM source_versions5689 WHERE matter=? AND source_id=? AND sha256<>? "
                           "ORDER BY importe_le DESC LIMIT 1", (dossier, v['source_id'], v['sha256'])).fetchone()
    if prec:
        out['version_de'] = {'version_id': prec['version_id'], 'nom': PurePosixPath(prec['path'] or '').name, 'importe_le': prec['importe_le']}
    for r in desk.db.execute('SELECT version_id, path FROM source_versions5689 WHERE matter=? AND sha256=? AND source_id<>? LIMIT 3',
                             (dossier, v['sha256'], v['source_id'])):
        out['doublons'].append({'version_id': r['version_id'], 'nom': PurePosixPath(r['path'] or '').name, 'chemin': r['path']})
    if _table(desk, 'contentieux_exhibits5689'):
        r = desk.db.execute("SELECT cote, numero, titre FROM contentieux_exhibits5689 WHERE matter=? AND sha256=? AND statut NOT LIKE 'retir%' "
                            "ORDER BY updated DESC LIMIT 1", (dossier, v['sha256'])).fetchone()
        if r:
            out['registre'] = {'cote': r['cote'], 'numero': r['numero'], 'titre': r['titre']}
    return out


def _numero(rattache, v):
    return str((rattache.get('registre') or {}).get('numero') or v.get('piece_numero') or '').strip()


def signaler(desk, mid, v, acteur=None):
    """À l'enregistrement d'une pièce vérifiée : crée (ou retrouve) la reprise, puis met la mesure en file. Rend l'identifiant ou None."""
    v = dict(v)
    if v.get('etat') == 'retiree' or v.get('categorie') in CATEGORIES_EXCLUES:
        return None
    schema(desk)
    dossier = str(mid)
    if desk.db.in_transaction:
        desk.db.commit()
    deja = desk.db.execute('SELECT id FROM rp56122_reprises WHERE dossier=? AND sha256=?', (dossier, v['sha256'])).fetchone()
    if deja:
        return deja['id']
    r = rattachement(desk, dossier, v)
    partie = str(v.get('emetteur') or v.get('piece_partie') or '').strip()
    titre = str(v.get('piece_titre') or PurePosixPath(v.get('path') or '').stem or 'Pièce reçue')[:300]
    rid = uuid.uuid4().hex
    now = _now(desk)
    owner = str((acteur or ('agent_cabinet', 'agent'))[0])
    desk.db.execute('INSERT OR IGNORE INTO rp56122_reprises(id,dossier,version_id,source_id,sha256,titre,path,categorie,document_date,partie,partie_relevee,'
                    'numero,rattachement,selection,acteur,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (rid, dossier, v['version_id'], str(v.get('source_id') or ''), v['sha256'], titre, str(v.get('path') or ''), str(v.get('categorie') or ''),
                     str(v.get('document_date') or ''), partie[:200], 1 if partie else 0, _numero(r, v)[:30], json.dumps(r, ensure_ascii=False),
                     json.dumps(selection(desk, dossier, v), ensure_ascii=False), owner[:160], now, now))
    desk.db.commit()
    row = desk.db.execute('SELECT id FROM rp56122_reprises WHERE dossier=? AND sha256=?', (dossier, v['sha256'])).fetchone()
    desk.audit('reprise56122_signalee', {'reprise': row['id'], 'matter': dossier})
    _mettre_en_file(desk, row['id'])
    return row['id']


def _mettre_en_file(desk, rid):
    try:
        job = desk.enqueue(JOB, {'id': rid}, origin='automatique')
    except Stop:
        return None
    desk.db.execute('UPDATE rp56122_reprises SET job_id=? WHERE id=?', (job if isinstance(job, int) else None, rid))
    desk.db.commit()
    return job


# ---------------------------------------------------------------------------------------------------- sélectionner
def selection(desk, dossier, v, effet=None):
    """Contexte retenu (avec sa source) puis outils retenus et écartés (avec leur raison). Lecture seule."""
    from .competences5683 import droit_du_dossier
    from .confidentiel5664 import is_confidential
    fiche = None
    if _table(desk, 'dossiers5697'):
        fiche = desk.db.execute('SELECT nature, confidentialite, juridiction FROM dossiers5697 WHERE id=?', (dossier,)).fetchone()
    droit = droit_du_dossier(desk, dossier)
    juridiction = droit.get('juridiction') or (fiche['juridiction'] if fiche else '')
    try:
        date_reglee = str(desk.settings('sources470:fact_date:' + dossier, '') or '')
    except Exception:   # noqa: BLE001
        date_reglee = ''
    date_utile, source_date = (date_reglee, 'réglage du dossier') if date_reglee else ((v.get('document_date') or ''), 'date de la pièce') if v.get('document_date') else ('', '')
    try:
        from .delta56100 import est_contentieux
        contentieux = est_contentieux(desk, dossier)
    except (Stop, sqlite3.Error):
        contentieux = False
    nature = (fiche['nature'] if fiche and fiche['nature'] in ('contentieux', 'conseil') else ('contentieux' if contentieux else ''))
    confidentiel_piece = bool(v.get('path')) and is_confidential(v.get('path'))
    confidentiel_dossier = bool(fiche and fiche['confidentialite'] not in ('', 'cabinet'))
    contexte = [
        {'cle': 'droit', 'libelle': 'Droit applicable', 'valeur': droit.get('valeur') or 'Droit français', 'source': droit.get('source') or 'par défaut'},
        {'cle': 'juridiction', 'libelle': 'Juridiction', 'valeur': juridiction or '', 'source': 'fiche du dossier' if juridiction else 'à préciser'},
        {'cle': 'date', 'libelle': 'Date utile', 'valeur': date_utile, 'source': source_date or 'à préciser'},
        {'cle': 'mission', 'libelle': 'Mission', 'valeur': {'contentieux': 'Contentieux', 'conseil': 'Conseil'}.get(nature, ''),
         'source': 'registre des dossiers' if nature else 'à préciser'},
        {'cle': 'confidentialite', 'libelle': 'Confidentialité',
         'valeur': 'Pièce confidentielle' if confidentiel_piece else ('Dossier restreint' if confidentiel_dossier else 'Cabinet'),
         'source': 'pièce' if confidentiel_piece else 'fiche du dossier'},
    ]
    effet = effet or {}
    passages = effet.get('passages') or []
    montants = any(k[0] == 'montant' for k in (tuple(x) for x in effet.get('cles_piece') or []))
    cite_article = bool(effet.get('articles'))

    def outil(cle, libelle, retenu, raison):
        return {'cle': cle, 'libelle': libelle, 'retenu': bool(retenu), 'raison': raison}
    outils = [outil('reperage', 'Repérage des passages touchés', True, 'Toujours : lecture des documents du cabinet, sans IA.')]
    if passages:
        outils.append(outil('adverse', 'Relire comme le confrère adverse', True, 'Un document du cabinet est touché : relisez-le après la reprise.'))
    else:
        outils.append(outil('adverse', 'Relire comme le confrère adverse', False, 'Aucun passage touché dans vos documents.'))
    outils.append(outil('montants', 'Contrôle des montants et du décompte', montants,
                        'La pièce contient des montants.' if montants else 'La pièce ne contient aucun montant.'))
    if not date_utile:
        outils.append(outil('textes', 'Version des textes à la date utile', False, 'Date utile inconnue : précisez-la dans le dossier.'))
    else:
        outils.append(outil('textes', 'Version des textes à la date utile', cite_article,
                            'Vos documents citent des articles : leur version à la date utile est à contrôler.' if cite_article
                            else 'Vos documents touchés ne citent aucun article.'))
    if confidentiel_piece:
        outils.append(outil('ia_note', 'Note de l’IA sur les nouvelles écritures', False, 'Pièce confidentielle : aucune IA.'))
    elif v.get('categorie') == 'acte_procedure' and contentieux:
        outils.append(outil('ia_note', 'Note de l’IA sur les nouvelles écritures', True, 'Écritures dans un dossier contentieux : note sourcée préparée, à relire.'))
    else:
        outils.append(outil('ia_note', 'Note de l’IA sur les nouvelles écritures', False, 'La pièce n’est pas une écriture de procédure.'))
    if confidentiel_dossier or confidentiel_piece:
        outils.append(outil('ia_externe', 'IA externe', False, 'Confidentialité du dossier ou de la pièce : seul le moteur local est permis.'))
    return Suite.selection_droits(desk, dossier, {'contexte': contexte, 'outils': outils})


# ---------------------------------------------------------------------------------------------------- mesurer l'effet
def documents_du_cabinet(desk, dossier):
    """Documents Word du cabinet dans le dossier : documents produits (registre des livrables) et projets classés."""
    chemins = []
    try:
        if _table(desk, 'prepared_items5689'):
            chemins += [r['path'] for r in desk.db.execute("SELECT path FROM prepared_items5689 WHERE matter_id=? AND lifecycle='current' AND lower(path) LIKE '%.docx' "
                                                          "ORDER BY updated DESC LIMIT ?", (dossier, DOCS_MAX))]
        chemins += [r['path'] for r in desk.db.execute("SELECT path FROM source_versions5689 WHERE matter=? AND categorie='projet' AND etat='courante' "
                                                      "AND lower(path) LIKE '%.docx' ORDER BY importe_le DESC LIMIT ?", (dossier, DOCS_MAX))]
    except sqlite3.Error:
        pass
    if _table(desk, 'prepared_items5689'):
        # La file est commune. Les documents à droit supplémentaire restent dans leur propre circuit.
        exclus = {r[0] for r in desk.db.execute("SELECT path FROM prepared_items5689 WHERE matter_id=? AND lifecycle='current' "
                                               "AND (required_right<>'' OR production_state<>'verified')", (dossier,))}
        chemins = [p for p in chemins if p not in exclus]
    return list(dict.fromkeys(c for c in chemins if c))[:DOCS_MAX]


def enregistrer_depart(desk, path, textes, origine, sha=''):
    """Projet de départ d'un document du cabinet (texte de la première version connue) ; jamais remplacé une fois posé."""
    schema(desk)
    desk.db.execute('INSERT OR IGNORE INTO rp56122_departs(path,sha256,textes,origine,created) VALUES(?,?,?,?,?)',
                    (str(path), str(sha), json.dumps([str(t) for t in textes], ensure_ascii=False), str(origine)[:40], _now(desk)))
    desk.db.commit()


def depart(desk, path):
    """Textes du projet de départ : table propre, sinon première version importée du même fichier ; inconnu : None."""
    schema(desk)
    r = desk.db.execute('SELECT textes FROM rp56122_departs WHERE path=?', (str(path),)).fetchone()
    if r:
        return json.loads(r['textes'])
    try:
        v = desk.db.execute('SELECT version_id FROM source_versions5689 WHERE path=? ORDER BY importe_le ASC, rowid ASC LIMIT 1', (str(path),)).fetchone()
    except sqlite3.Error:
        v = None
    textes = _segments(desk, v['version_id']) if v else []
    return textes or None


def _historique_sorties(desk, dossier):
    """Uniquement les statuts du dossier. Ni destinataire, ni lien de partage, ni texte libre de la preuve."""
    par_sha, par_chemin, limites = {}, {}, []
    def ajouter(path, sha, nature, libelle, date=''):
        info = {'nature': nature, 'libelle': libelle, 'quand': str(date or '')[:10]}
        if re.fullmatch('[a-fA-F0-9]{64}', str(sha or '')):
            par_sha.setdefault(sha.lower(), {}).setdefault(nature, info)
        if path:
            par_chemin.setdefault(path, set()).add(str(sha or '').lower())

    def rows(table, sql):
        try:
            if _table(desk, table):
                yield from desk.db.execute(sql, (dossier,))
        except sqlite3.Error:
            limites.append(table)
    for r in rows('pieces520_comms', 'SELECT path,sha256,day FROM pieces520_comms WHERE matter=? ORDER BY day DESC'):
        ajouter(r['path'], r['sha256'], 'communique', 'Communication inscrite au registre', r['day'])
    for r in rows('prepared_items5689', "SELECT path,sha256 FROM prepared_items5689 WHERE matter_id=? AND deposit_state='depose'"):
        ajouter(r['path'], r['sha256'], 'depot', 'Dépôt enregistré, envoi à vérifier')
    for r in rows('remises5697', "SELECT fichiers,preuve FROM remises5697 WHERE matter=? ORDER BY updated DESC"):
        try:
            preuve = json.loads(r['preuve'] or '{}')
            fichiers = json.loads(r['fichiers'] or '[]')
            if not isinstance(preuve, dict) or not isinstance(fichiers, list):
                raise ValueError()
            for cle, champ, libelle in [('transmission', 'preuve', 'Transmission déclarée'), ('acces', 'constat', 'Accès constaté à la remise')]:
                trace = preuve.get(cle)
                if trace is None:
                    continue
                if not isinstance(trace, dict) or not str(trace.get(champ) or '').strip():
                    raise ValueError()
                for f in fichiers:
                    if not isinstance(f, dict) or not isinstance(f.get('path'), str):
                        raise ValueError()
                    ajouter(f['path'], f.get('sha256'), cle, libelle, trace.get('date'))
        except (ValueError, TypeError):
            limites.append('remises5697')
    return par_sha, par_chemin, bool(limites)


def _relire_sorties(desk, dossier, effet, cache=None):
    """Relire aussi les anciennes mesures. Un chemin ne prouve jamais l'identité de version."""
    if not effet.get('documents'):
        return
    if cache is None:
        cache = {}
    if dossier not in cache:
        cache[dossier] = _historique_sorties(desk, dossier)
    par_sha, par_chemin, incomplet = cache[dossier]
    for d in effet['documents']:
        sha = str(d.get('sha') or '').lower()
        traces = list(par_sha.get(sha, {}).values())
        d['transmis'] = [t for t in traces if t['nature'] in ('communique', 'transmission')]
        indices = [t for t in traces if t['nature'] not in ('communique', 'transmission')]
        if any(not ancien or ancien != sha for ancien in par_chemin.get(d.get('chemin'), ())):
            indices.append({'nature':'version', 'libelle':'Même chemin, version différente ou inconnue', 'quand':''})
        if incomplet:
            indices.append({'nature':'incomplet', 'libelle':'Historique incomplet, vérifier les sorties', 'quand':''})
        d['indices_sortie'] = indices


def transmissions(desk, dossier, path, sha):
    doc = {'chemin': path, 'sha': sha}
    _relire_sorties(desk, dossier, {'documents': [doc]})
    return doc['transmis']


def _depart_proche(textes_depart, bloc):
    if not textes_depart:
        return ''
    meilleur, ratio = '', 0.0
    for t in textes_depart:
        r = difflib.SequenceMatcher(a=_norme(t), b=_norme(bloc), autojunk=False).ratio()
        if r > ratio:
            meilleur, ratio = t, r
    return meilleur if ratio >= RATIO_DEPART else ''


def _phrase_de(texte, forme):
    for p in _phrases(texte):
        if forme in p:
            return p
    return texte


def _validee(phrase, depart_phrases):
    """Phrase écrite ou modifiée par l'avocat : absente du projet de départ ; départ inconnu : toujours validée."""
    return depart_phrases is None or _norme(phrase) not in depart_phrases


def _cite_piece(texte, numero, titre):
    from .contentieux_pieces5689 import cle_numero
    if numero:
        for m in PIECE_NUM.finditer(texte):
            if cle_numero(m.group(1)) == cle_numero(numero):
                return 'pièce n° ' + numero
    t = fold(titre or '')
    if len(t) >= 12 and t in fold(texte):
        return titre
    return ''


def analyser(blocs, piece, ancien, numero, titre, textes_depart, nom, path):
    """Passages d'UN document touchés par la pièce. ``blocs`` : [{'block_id','text'}] ; ``piece`` / ``ancien`` : textes des segments de
    la pièce (nouvelle version) et de sa version précédente (liste vide s'il n'y en a pas)."""
    cles_piece = {k for k, _f in valeurs('\n'.join(piece))}
    if ancien:     # nouvelle version : seules les valeurs apparues sont « à confronter » ; celles qui restent ne changent rien
        cles_piece -= {k for k, _f in valeurs('\n'.join(ancien))}
    disparues, remplacees = paires(ancien, piece) if ancien else (set(), {})
    depart_phrases = None if textes_depart is None else {_norme(p) for t in textes_depart for p in _phrases(t)}
    out, ecarts = [], {}

    def passage(b, code, detail, forme='', proposition='', valeur=''):
        phrase = _phrase_de(b['text'], forme) if forme else b['text']
        out.append({'id': _sha('%s|%s|%s|%s' % (path, b['block_id'], code, valeur or detail))[:16], 'chemin': path, 'nom': nom, 'bloc': b['block_id'],
                    'code': code, 'lien': RAISONS[code][0], 'raison': RAISONS[code][1], 'detail': detail, 'extrait': b['text'], 'phrase': phrase,
                    'depart': _depart_proche(textes_depart, b['text']), 'proposition': proposition,
                    'conflit': bool(proposition) and _validee(phrase, depart_phrases), 'depart_connu': textes_depart is not None})

    for b in blocs:
        texte = b['text']
        cite = _cite_piece(texte, numero, titre)
        if cite:
            passage(b, 'piece_citee_version' if ancien else 'piece_citee', cite)
        vus = set()
        for cle, forme in valeurs(texte):
            if cle in vus:
                continue
            vus.add(cle)
            if cle in disparues:
                nouvelle = remplacees.get(cle)
                proposition = texte.replace(forme, nouvelle[1]) if nouvelle else ''
                if nouvelle and cle[0] == 'montant':
                    ecarts[b['block_id']] = (cle[1], nouvelle[0][1])
                passage(b, 'valeur_disparue', '« %s »' % forme + (' → « %s »' % nouvelle[1] if nouvelle else ''), forme, proposition, '%s:%s' % cle)
            elif cle in cles_piece:
                passage(b, 'valeur_commune', '« %s »' % forme, forme, '', '%s:%s' % cle)
    if ecarts:     # un total qui reprend une ligne touchée : recalculé si la ligne est remplacée
        delta = sum(n - a for a, n in set(ecarts.values()))     # une même valeur citée deux fois (ligne et phrase) ne compte qu'une fois
        for b in blocs:
            if b['block_id'] in ecarts or not TOTAL.search(b['text']):
                continue
            montants = [(k, f) for k, f in valeurs(b['text']) if k[0] == 'montant']
            if len(montants) != 1:
                continue
            (cle, forme) = montants[0]
            nouveau = _format_montant(cle[1] + delta, forme)
            passage(b, 'total_touche', '« %s » → « %s »' % (forme, nouveau), forme, b['text'].replace(forme, nouveau), 'total:%s' % cle[1])
    vus, uniques = set(), []
    for p in sorted(out, key=lambda p: RANG_RAISON[p['code']]):
        if p['id'] not in vus:
            vus.add(p['id'])
            uniques.append(p)
    return uniques


def mesurer(desk, rid, client=None):
    """Lit les documents Word du cabinet, repère les passages touchés, avertit des documents déjà transmis ; aucun modèle, aucune écriture
    dans les documents."""
    from . import docx_suivi56122 as D
    r = _reprise(desk, rid)
    if r['etat'] in ('traitee', 'ecartee'):
        raise Stop('reprise_close')
    v = desk.db.execute('SELECT * FROM source_versions5689 WHERE version_id=?', (r['version_id'],)).fetchone()
    v = dict(v) if v else {'version_id': r['version_id'], 'source_id': r['source_id'], 'sha256': r['sha256'], 'path': r['path'],
                           'categorie': r['categorie'], 'document_date': r['document_date'], 'piece_numero': r['numero']}
    rattache = json.loads(r['rattachement'] or '{}')
    piece = _segments(desk, r['version_id'])
    ancien = _segments(desk, rattache['version_de']['version_id']) if rattache.get('version_de') else []
    c = _client(desk, client)
    documents, passages, erreurs, articles = [], [], [], False
    chemins = documents_du_cabinet(desk, r['dossier'])
    limites = Suite.etat_source(desk, r)
    if len(chemins) >= DOCS_MAX:
        limites.append('Limite de documents atteinte. Vérifier la liste du dossier.')
    for path in chemins:
        if not Suite.appartient(desk, r['dossier'], path):
            continue
        nom = PurePosixPath(path).name
        try:
            raw = c.download(c.stat(path))
            blocs = D.blocs(raw)
        except Exception as ex:   # noqa: BLE001 — un document illisible est dit, jamais compté comme intact
            erreurs.append({'nom': nom, 'code': 'document_illisible'})
            continue
        sha = _sha(raw)
        trouves = analyser(blocs, piece, ancien, r['numero'], r['titre'], depart(desk, path), nom, path)
        if trouves:
            articles = articles or any(re.search(r'(?i)\barticles?\s+[LRD]?\.?\s?\d', b['text']) for b in blocs)
        suivi = Suite.usage(desk, r, path, sha)
        if suivi.get('alerte'):
            limites.append(suivi['alerte'])
        documents.append({'chemin': path, 'nom': nom, 'sha': sha, 'suivi': suivi, 'passages': len(trouves), 'transmis': [],
                          'depart_connu': depart(desk, path) is not None})
        passages += trouves
    if Suite.etat_source(desk,r):
        passages = []
        for doc in documents:
            doc['passages'] = 0
    if len(passages) > PASSAGES_MAX:
        limites.append('Passages trop nombreux. Relire le document entier.')
    passages = passages[:PASSAGES_MAX]
    effet = {'precautions': list(dict.fromkeys(limites)), 'documents': documents, 'passages': passages, 'erreurs': erreurs, 'mesure_le': _now(desk), 'articles': articles,
             'cles_piece': sorted({k for k, _f in valeurs('\n'.join(piece))})}
    etat = 'a_decider' if (erreurs or limites or passages or rattache.get('doublons') or rattache.get('version_de') or not r['partie_relevee']) else 'sans_effet'
    _relire_sorties(desk, r['dossier'], effet)
    ancien_effet = json.loads(r['effet'] or '{}')
    if ancien_effet.get('cession') or ancien_effet.get('recalcul_requis'):
        effet['recalcul_requis'] = True
        etat = 'a_decider'
    sel = selection(desk, r['dossier'], v, effet)
    ligne = desk.db.execute('UPDATE rp56122_reprises SET effet=?, selection=?, etat=?, updated=? WHERE id=? AND effet=? AND etat=?',
                    (json.dumps(effet, ensure_ascii=False), json.dumps(sel, ensure_ascii=False), etat, _now(desk), r['id'], r['effet'], r['etat']))
    if not ligne.rowcount:
        desk.db.rollback()
        raise Stop('cession_changee')
    desk.db.commit()
    desk.audit('reprise56122_mesuree', {'reprise': r['id'], 'matter': r['dossier'], 'documents': len(documents), 'passages': len(passages),
                                       'transmis': sum(1 for d in documents if d['transmis'] and d['passages'])})
    return {'etat': etat, 'passages': len(passages)}


def executer(desk, args):
    """Travail sans modèle : mesure de l'effet (lancé à la réception de la pièce, ou par « Mesurer à nouveau »)."""
    return mesurer(desk, (args or {}).get('id'))


# ---------------------------------------------------------------------------------------------------- vue et décisions
def _reprise(desk, rid):
    schema(desk)
    row = desk.db.execute('SELECT * FROM rp56122_reprises WHERE id=?', (str(rid or ''),)).fetchone()
    if not row:
        raise Stop('reprise_introuvable')
    return row


def _acces(desk, acteur, rid):
    """Reprise d'un dossier que la personne peut voir (droits relus) ; un dossier réservé répond comme une reprise absente."""
    from .membres5650 import hidden_for
    owner, role = acteur
    r = _reprise(desk, rid)
    if r['dossier'] in hidden_for(desk.c['state_dir'], owner, role):
        raise Stop('reprise_introuvable')
    return r


def _ouverte(r):
    if r['etat'] in ('traitee', 'ecartee'):
        raise Stop('reprise_close')


def _decisions(desk, rid):
    return {d['passage']: dict(d) for d in desk.db.execute('SELECT * FROM rp56122_decisions WHERE reprise=?', (rid,))}


def _sorties(desk, rid):
    return {s['nature']: dict(s) for s in desk.db.execute('SELECT * FROM rp56122_sorties WHERE reprise=?', (rid,))}


def _sortie(desk, rid, nature, etat, reference, owner):
    desk.db.execute('INSERT OR REPLACE INTO rp56122_sorties(reprise,nature,etat,reference,acteur,updated) VALUES(?,?,?,?,?,?)',
                    (rid, nature, etat, str(reference)[:800], str(owner), _now(desk)))


def _nom_dossier(desk, dossier):
    from .common import matter_display
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(dossier)), None)
    return matter_display(m) if m else str(dossier)


def vue(desk, acteur, rid):
    r = _acces(desk, acteur, rid)
    effet = json.loads(r['effet'] or '{}')
    _relire_sorties(desk, r['dossier'], effet)
    etat_piece = Suite.etat_source(desk,r)
    effet['precautions'] = list(dict.fromkeys(effet.get('precautions', []) + etat_piece))
    if etat_piece:
        effet['source_indisponible'] = True
        effet['passages'] = []
        for doc in effet.get('documents',[]):
            doc['passages'] = 0
    effet['revision'] = _sha(r['effet'])
    decisions = _decisions(desk, r['id'])
    for p in effet.get('passages') or []:
        d = decisions.get(p['id'])
        p['decision'] = {k: d[k] for k in ('decision', 'texte', 'etat')} if d else None
        if 'cession' in effet and not p.get('calcul'):
            p.update(proposition='', conflit=False)
        p['par_defaut'] = 'proposition' if (p['proposition'] and not p['conflit']) else ''
    sorties = _sorties(desk, r['id'])
    passages = effet.get('passages') or []
    return {'id': r['id'], 'dossier': r['dossier'], 'dossier_nom': _nom_dossier(desk, r['dossier']), 'titre': r['titre'], 'nom': PurePosixPath(r['path'] or '').name,
            'chemin': r['path'], 'partie': r['partie'], 'partie_relevee': bool(r['partie_relevee']), 'numero': r['numero'], 'date_piece': r['document_date'],
            'etat': r['etat'], 'etat_libelle': ETATS.get(r['etat'], r['etat']), 'motif': r['motif'],
            'rattachement': json.loads(r['rattachement'] or '{}'), 'rattachement_etat': r['rattachement_etat'],
            'selection': selection(desk, r['dossier'], dict(r), effet), 'effet': effet,
            'conflits': sum(1 for p in passages if p['conflit'] and not p.get('decision')),
            'courriel': courriel_texte(desk, r, effet),
            'sorties': [{'cle': k, 'libelle': l, 'etat': (sorties.get(k) or {}).get('etat', ''),
                         'etat_libelle': ETATS_SORTIE.get((sorties.get(k) or {}).get('etat', ''), ''), 'reference': (sorties.get(k) or {}).get('reference', '')}
                        for k, l in SORTIES],
            'liens': [{'cle': k, 'libelle': l} for k, l in LIENS], 'decisions': DECISIONS,
            'limites': ['Passages repérés par les dates, les montants, le numéro et l’intitulé de la pièce : relisez aussi le reste du document.',
                        'Le projet de départ n’est connu que pour les documents importés ou produits dans AxiorHub ; sinon, chaque phrase est tenue pour validée.',
                        'Rien n’est envoyé ni appliqué sans votre geste : le courriel reste un brouillon, l’acte passe par la vue scindée.']}


def rattacher(desk, acteur, rid, partie='', doublon=''):
    owner, _role = acteur
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    partie = re.sub(r'\s+', ' ', str(partie or '')).strip()[:200] or r['partie']
    if doublon == 'meme':
        desk.db.execute("UPDATE rp56122_reprises SET etat='ecartee', motif='doublon', rattachement_etat='confirme', updated=? WHERE id=?", (_now(desk), r['id']))
        desk.db.commit()
        desk.audit('reprise56122_doublon', {'reprise': r['id'], 'matter': r['dossier']})
        return {'message': 'Même pièce : la reprise est écartée, rien n’est repris deux fois.'}
    desk.db.execute("UPDATE rp56122_reprises SET partie=?, partie_relevee=?, rattachement_etat='confirme', updated=? WHERE id=?",
                    (partie, 1 if partie else 0, _now(desk), r['id']))
    desk.db.commit()
    return {'message': 'Rattachement confirmé.'}


def decider(desk, acteur, rid, pid, decision, texte=''):
    owner, _role = acteur
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    p = next((x for x in json.loads(r['effet'] or '{}').get('passages') or [] if x['id'] == str(pid or '')), None)
    if not p:
        raise Stop('passage_introuvable')
    if decision in ('modifier', 'proposition'):
        effet = json.loads(r['effet'] or '{}')
        Suite.verifier(desk,r,effet)
        if 'cession' in effet and (decision == 'modifier' or p.get('calcul') != effet['cession']['id']):
            raise Stop('cession_interne')
    texte = str(texte or '').strip()
    if len(texte) > TEXTE_MAX:
        raise Stop('texte_trop_long')
    if decision == 'annuler':
        desk.db.execute("DELETE FROM rp56122_decisions WHERE reprise=? AND passage=? AND etat='retenue'", (r['id'], p['id']))
        desk.db.commit()
        return {'message': 'Choix retiré.'}
    if decision not in DECISIONS:
        raise Stop('decision_reprise_invalide')
    if decision == 'proposition' and not p['proposition']:
        raise Stop('proposition_absente')
    if decision == 'modifier' and (not texte or texte == p['extrait']):
        raise Stop('texte_requis')
    desk.db.execute('INSERT OR REPLACE INTO rp56122_decisions(reprise,passage,decision,texte,etat,acteur,created) VALUES(?,?,?,?,?,?,?)',
                    (r['id'], p['id'], decision, texte if decision == 'modifier' else '', 'retenue', str(owner), _now(desk)))
    desk.db.commit()
    desk.audit('reprise56122_decision', {'reprise': r['id'], 'decision': decision, 'conflit': bool(p['conflit'])})
    return {'message': {'garder': 'Votre phrase est conservée à l’identique.', 'proposition': 'Proposition retenue : elle sera écrite en suivi des modifications.',
                        'modifier': 'Texte retenu : il sera écrit en suivi des modifications.', 'rien': 'Passage revu : rien à changer.'}[decision]}


def a_appliquer(passages, decisions):
    """Remplacements à écrire : décisions « proposition » ou « modifier », et propositions sans conflit non tranchées. Un conflit non
    tranché arrête tout (la phrase validée n'est jamais remplacée sans choix)."""
    out = []
    for p in passages:
        d = decisions.get(p['id'])
        if d and d['etat'] != 'retenue':
            continue
        choix = d['decision'] if d else ('proposition' if p['proposition'] and not p['conflit'] else '')
        if not d and p['proposition'] and p['conflit']:
            raise Stop('conflits_a_trancher')
        if choix == 'proposition':
            out.append((p, p['proposition']))
        elif choix == 'modifier':
            out.append((p, d['texte']))
    return out


def appliquer(desk, acteur, rid, client=None):
    """Sortie « acte » : une session de la vue scindée par document, avec ses propositions ; rien n'est écrit avant « Appliquer »."""
    from . import vue_scindee56122 as V
    owner, _role = acteur
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    effet = json.loads(r['effet'] or '{}')
    Suite.verifier(desk,r,effet)
    candidats = effet.get('passages') or []
    if 'cession' in effet:
        candidats = [p for p in candidats if p.get('calcul') == effet['cession']['id']]
    retenus = a_appliquer(candidats, _decisions(desk, r['id']))
    if not retenus:
        raise Stop('rien_a_appliquer')
    par_doc = {}
    for p, texte in retenus:
        par_doc.setdefault(p['chemin'], []).append((p, texte))
    shas = {d['chemin']: d['sha'] for d in effet.get('documents') or []}
    if 'cession' in effet:
        # Relire toutes les empreintes avant la première préparation en cas de modification concurrente.
        nc = _client(desk,client)
        for path in par_doc:
            if not Suite.appartient(desk,r['dossier'],path) or _sha(nc.download(nc.stat(path))) != shas.get(path):
                raise Stop('cession_changee')
    sessions = []
    for path, lot in par_doc.items():
        sid = V.ouvrir(desk, acteur, path, client)['id']
        s = desk.db.execute('SELECT * FROM vs56122_sessions WHERE id=?', (sid,)).fetchone()
        change = s['source_sha'] != shas.get(path)
        if change and 'cession' in effet:
            raise Stop('cession_changee')
        resume = '%d modification(s) issues de la reprise après la pièce « %s ».%s' % (
            len(lot), r['titre'], ' Le document a changé depuis la mesure : chaque modification sera relue au moment de l’appliquer.' if change else '')
        did = uuid.uuid4().hex
        now = _now(desk)
        desk.db.execute('INSERT INTO vs56122_demandes VALUES(?,?,?,?,?,?,?,?,?)', (did, sid, 'Reprise après une nouvelle pièce', 'reprise_piece', 'pret',
                                                                                 json.dumps({'summary': resume, 'impacts': [], 'limites': []}, ensure_ascii=False), 0, now, now))
        V._enregistrer_props(desk, s, did, [([{'action': 'replace_text', 'block_id': p['bloc'], 'expected': p['extrait'], 'replacement': texte}],
                                             (p['raison'] + ' ' + p['detail']).strip()) for p, texte in lot])
        sessions.append({'chemin': path, 'nom': PurePosixPath(path).name, 'session': sid, 'modifications': len(lot)})
    desk.db.execute("UPDATE rp56122_decisions SET etat='transmise' WHERE reprise=? AND decision IN ('proposition','modifier') AND etat='retenue'", (r['id'],))
    _sortie(desk, r['id'], 'acte', 'preparee', json.dumps(sessions, ensure_ascii=False), owner)
    desk.db.commit()
    desk.audit('reprise56122_acte', {'reprise': r['id'], 'documents': len(sessions), 'modifications': len(retenus)})
    return {'sessions': sessions, 'message': '%d modification(s) préparée(s) dans la vue scindée : appliquez-les dans chaque document.' % len(retenus)}


# ---------------------------------------------------------------------------------------------------- courriel, bordereau, note
def courriel_texte(desk, r, effet):
    """Courriel au client écrit par le code (jamais par l'IA) ; l'avocat le modifie avant de le déposer dans ses brouillons."""
    if effet.get('recalcul_requis') or effet.get('source_indisponible'):
        return {'objet':'','corps':''}
    if 'cession' in effet:
        return effet['cession']['courriel']
    documents = [d for d in effet.get('documents') or [] if d['passages']]
    lignes = ['Bonjour,', '', 'Nous avons reçu la pièce « %s »%s.' % (r['titre'], ' (%s)' % r['partie'] if r['partie'] else '')]
    if documents:
        lignes.append('Elle touche %d passage(s) de nos écritures (%s), que nous revoyons.' % (
            sum(d['passages'] for d in documents), ', '.join(d['nom'] for d in documents)))
    else:
        lignes.append('Nous examinons son incidence éventuelle sur le dossier.')
    # L'historique concerne le cabinet. Le destinataire réel du brouillon n'est pas encore choisi.
    lignes += ['Nous revenons vers vous rapidement.', '', 'Bien cordialement,']
    return {'objet': 'Nouvelle pièce reçue : %s' % r['titre'], 'corps': '\n'.join(lignes)}


def _boite(cfg):
    from .mailbox import Mailbox
    return Mailbox(cfg)


def courriel(desk, acteur, rid, destinataires, objet, corps):
    """Sortie « courriel » : brouillon déposé dans la messagerie (jamais envoyé) ; l'envoi, par l'avocat, vaut accord."""
    from .drafts440 import parse_recipients
    from .sens5643 import check_recipients
    owner, _role = acteur
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    corps = str(corps or '').replace('\r\n', '\n').strip()
    objet = re.sub(r'[\r\n]+', ' ', str(objet or '')).strip()[:300]
    effet = json.loads(r['effet'] or '{}')
    Suite.verifier(desk,r,effet)
    if 'cession' in effet and {'objet':objet,'corps':corps} != effet['cession']['courriel']:
        raise Stop('cession_courriel')
    if not corps:
        raise Stop('courriel_vide')
    if len(corps) > 20000:
        raise Stop('texte_trop_long')
    cfg = desk.c['mail']
    to = parse_recipients(destinataires, 'destinataires')
    if not to:
        raise Stop('destinataire_requis')
    check_recipients(to, [], cfg)
    key = _sha('reprise56122|%s|%s|%s' % (r['id'], objet, uuid.uuid4().hex))
    msg = EmailMessage(policy=email_policy.SMTP)
    msg['From'] = formataddr((cfg.get('from_name') or '', cfg['from_address']))
    msg['To'] = to
    msg['Subject'] = objet or '(sans objet)'
    from datetime import datetime, timezone
    msg['Date'] = format_datetime(datetime.now(timezone.utc))
    msg['Message-ID'] = '<axiorhub-reprise-%s@mail-agent.local>' % key[:40]
    msg['X-AxiorHub-Draft-Key'] = key
    msg['X-AxiorHub-Origine'] = 'reprise56122'
    from .verify470 import gate_for_config, mark_message
    checked, marked, _rapport = gate_for_config(desk.c, corps, r['dossier'], 'mail', key)
    from .signature56102 import effective, poser
    poser(msg, checked, effective(desk, owner))
    mark_message(msg, marked)
    from .courrier5632 import add_agent_bcc
    msg = add_agent_bcc(desk.c['state_dir'], msg)
    box = _boite(cfg)
    try:
        box.append_draft(msg)
        box.verify_draft(msg)
    finally:
        box.close()
    _sortie(desk, r['id'], 'courriel', 'deposee', cfg.get('drafts') or '', owner)
    desk.db.commit()
    desk.audit('reprise56122_courriel', {'reprise': r['id'], 'matter': r['dossier'], 'envoi': False})
    return {'message': 'Brouillon déposé : relisez-le et envoyez-le depuis la messagerie. Rien n’a été envoyé.', 'dossier_messagerie': cfg.get('drafts') or ''}


def bordereau(desk, acteur, rid, cote, numero, titre=''):
    """Sortie « bordereau » : la pièce entre au registre des pièces du dossier (même service que « Ajouter au bordereau »)."""
    from . import contentieux_pieces5689 as P
    owner, role = acteur
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    if cote not in ('cabinet', 'adverse', 'commun'):
        raise Stop('cote_invalide')
    numero = re.sub(r'\s+', ' ', str(numero or '')).strip()[:30]
    if not numero:
        raise Stop('numero_piece_requis')
    P.ajouter(desk, r['dossier'], {'cle': 'reprise56122-' + r['id'], 'cote': cote, 'numero': numero, 'titre': str(titre or r['titre'])[:300],
                                   'partie': r['partie'], 'path': r['path'], 'sha256': r['sha256']}, owner, role)
    desk.db.execute('UPDATE rp56122_reprises SET numero=?, updated=? WHERE id=?', (numero, _now(desk), r['id']))
    _sortie(desk, r['id'], 'bordereau', 'ajoutee', numero, owner)
    desk.db.commit()
    return {'message': 'Pièce ajoutée au registre des pièces. Rien n’est communiqué.', 'numero': numero}


def note_lignes(desk, r, vue_):
    lignes = ['Pièce : %s%s.' % (r['titre'], ' (%s)' % r['partie'] if r['partie'] else ''), '']
    calc = vue_['effet'].get('cession')
    if calc:
        lignes += ['Contrôle interne du prix', calc['note'], 'Calcul ' + calc['id'],
                   'Mandat à revoir.' if not calc['autorise'] else 'Prix inférieur au plafond renseigné.']
        from .controles56122 import POSTES_PRIX
        for cle, libelle in (*POSTES_PRIX, ('nouvelle_dette','Dette corrigée')):
            x = calc['base'][cle]
            lignes.append('%s — %s EUR (%s, %s, %s)' % (libelle,x['montant'],x['date'],x['clause'],x['emplacement']))
    rat = vue_['rattachement']
    lignes.append('Rattachement')
    if rat.get('version_de'):
        lignes.append('- Nouvelle version de « %s ».' % rat['version_de']['nom'])
    for d in rat.get('doublons') or []:
        lignes.append('- Même contenu que « %s ».' % d['nom'])
    if rat.get('registre'):
        lignes.append('- Déjà au registre des pièces sous le n° %s.' % rat['registre']['numero'])
    lignes += ['', 'Contexte retenu']
    for c in vue_['selection'].get('contexte') or []:
        lignes.append('- %s : %s (%s).' % (c['libelle'], c['valeur'] or 'à préciser', c['source']))
    lignes += ['', 'Outils']
    for o in vue_['selection'].get('outils') or []:
        lignes.append('- %s : %s — %s' % (o['libelle'], 'retenu' if o['retenu'] else 'écarté', o['raison']))
    lignes += ['', 'Passages à revoir']
    passages = vue_['effet'].get('passages') or []
    if not passages:
        lignes.append('- Aucun passage touché.')
    for p in passages:
        d = p.get('decision')
        lignes.append('- %s, %s : %s %s%s' % (p['nom'], p['bloc'], p['raison'], p['detail'],
                                               (' — choix : %s.' % DECISIONS[d['decision']].lower()) if d else ''))
    traces = ['- %s (%s%s).' % (d['nom'], t['libelle'], ' le '+t['quand'] if t['quand'] else '')
              for d in vue_['effet'].get('documents') or [] if d['passages']
              for t in d.get('transmis', []) + d.get('indices_sortie', [])]
    if traces:
        lignes += ['', 'Historique des sorties à contrôler'] + traces
    lignes += ['', 'Note interne : elle n’est jamais communiquée.']
    return lignes


def note(desk, acteur, rid, client=None):
    """Sortie « note interne » : document Word déposé dans le dossier, jamais communiqué."""
    from . import notes5666
    owner, _role = acteur
    r = _acces(desk, acteur, rid)
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(r['dossier'])), None)
    resultat = notes5666.deposit(desk, _client(desk, client), m, 'Reprise après une nouvelle pièce', note_lignes(desk, r, vue(desk, acteur, rid)),
                                 label='Note interne')
    _sortie(desk, r['id'], 'note', 'note_deposee', resultat.get('chemin') or '', owner)
    desk.db.commit()
    desk.audit('reprise56122_note', {'reprise': r['id'], 'matter': r['dossier'], 'emplacement': resultat.get('emplacement', '')})
    return {'message': 'Note interne déposée dans le dossier ; elle n’est jamais communiquée.', 'chemin': resultat.get('chemin') or ''}


def terminer(desk, acteur, rid, ecarter=False, motif=''):
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    etat = 'ecartee' if ecarter else 'traitee'
    desk.db.execute('UPDATE rp56122_reprises SET etat=?, motif=?, updated=? WHERE id=?', (etat, str(motif or '')[:200], _now(desk), r['id']))
    desk.db.commit()
    desk.audit('reprise56122_' + etat, {'reprise': r['id'], 'matter': r['dossier']})
    return {'message': 'Reprise écartée.' if ecarter else 'Reprise terminée.'}


def relancer(desk, acteur, rid):
    r = _acces(desk, acteur, rid)
    _ouverte(r)
    desk.db.execute("UPDATE rp56122_reprises SET etat='a_mesurer', updated=? WHERE id=?", (_now(desk), r['id']))
    desk.db.commit()
    _mettre_en_file(desk, r['id'])
    return {'message': 'Mesure relancée.'}


# ---------------------------------------------------------------------------------------------------- Aujourd'hui
def lien(prefix, rid):
    return '%s/reprise?id=%s' % (prefix, rid)


def queue_items(desk, prefix='', actor='cabinet', role='administrateur'):
    """File commune « À décider » : une carte par reprise ouverte d'un dossier visible ; lecture seule."""
    from . import acces5697
    if not _table(desk, 'rp56122_reprises'):
        return []
    where, params = acces5697.dossiers_autorises(desk, (actor, role)).sql('dossier')
    cache_sorties = {}
    out = []
    for r in desk.db.execute("SELECT id,dossier,titre,etat,effet,created,updated FROM rp56122_reprises WHERE etat IN ('a_mesurer','a_decider') "
                             "AND (" + where + ") ORDER BY created DESC LIMIT 60", params):
        effet = json.loads(r['effet'] or '{}')
        _relire_sorties(desk, r['dossier'], effet, cache_sorties)
        indices = any(d['passages'] and d.get('indices_sortie') for d in effet.get('documents') or [])
        n = len(effet.get('passages') or [])
        docs = sum(1 for d in effet.get('documents') or [] if d['passages'])
        transmis = sum(1 for d in effet.get('documents') or [] if d['passages'] and d['transmis'])
        if r['etat'] == 'a_mesurer':
            consequence = 'Mesure de l’effet sur vos documents en cours.'
        elif effet.get('erreurs') or effet.get('precautions'):
            consequence = 'Vérification incomplète. Contrôlez les pièces et les documents avant de conclure.'
        elif n:
            consequence = '%d passage(s) à revoir dans %d document(s)%s. Rien n’est modifié ni envoyé sans votre accord.' % (
                n, docs, (' dont %d avec communication ou transmission déclarée' % transmis) if transmis else (' avec historique à vérifier' if indices else ''))
        else:
            consequence = 'Rattachement à confirmer ; aucun passage touché dans vos documents.'
        out.append({'class': 'reprise_piece', 'object': 'reprise56122:' + r['id'], 'revision': _sha('%s|%s|%d' % (r['etat'], r['updated'], n))[:20],
                    'matter': r['dossier'], 'when': r['created'], 'title': 'Reprise après une nouvelle pièce : ' + r['titre'],
                    'consequence': consequence, 'href': lien(prefix, r['id']), 'choices': ('ouvrir', 'reporter'),
                    'priority': 'haute' if transmis or indices else 'normale', 'priority_reason': 'Historique de sortie à contrôler' if transmis or indices else ''})
    return out


# ---------------------------------------------------------------------------------------------------- page et API
def page_html(prefix, rid):
    return ('<section class="rp122" data-rp122 data-id="%s" data-prefixe="%s">'
            '<div class="rp122-barre"><a class="ax-btn ghost" href="%s/aujourdhui">← Aujourd’hui</a><h1>Reprise après une nouvelle pièce</h1></div>'
            '<p class="ax-muted">Le logiciel a préparé la reprise : vérifiez, modifiez, puis validez chaque sortie. Rien n’est modifié ni envoyé '
            'sans votre geste ; vos phrases validées restent à l’identique.</p>'
            '<p class="ax-muted rp122-etat" role="status" aria-live="polite" data-rp122-etat>Chargement de la reprise…</p>'
            '<div data-rp122-corps></div>'
            # 5.6.122 (lot HN) : préparation des modifications par l'IA, chaque proposition relue par le code (conduite56122)
            '<section class="hn122 ax-card" data-hn122 data-hn122-reprise><h2 class="ng122-titre">Préparer les modifications avec l’IA</h2>'
            '<p class="ax-muted">Pour chaque passage que vous n’avez pas encore tranché : une rédaction, son motif, la nature de son appui '
            '(fait établi, allégation, hypothèse) et la phrase de la pièce qui l’appuie. Le code vérifie l’appui, les montants, les références '
            'et la limite du mandat ; rien n’est écrit dans le document sans votre choix.</p>'
            '<p class="hn122-actions"><button type="button" class="ax-btn" data-hn122-lancer>Préparer les modifications</button> '
            '<button type="button" class="ax-btn ghost" data-hn122-arreter hidden>Arrêter</button></p>'
            '<ol class="hn122-etapes" data-hn122-etapes></ol><p class="ax-muted" role="status" aria-live="polite" data-hn122-etat></p>'
            '<div data-hn122-resultat></div></section>'
            '<details class="rp122-limites"><summary>Limites de cette reprise</summary><ul data-rp122-limites></ul></details>'
            '<details class="ax-card" data-hv-chrono><summary>Mesurer mon temps</summary></details>'
            '</section><script defer src="%s/static/v56122-chrono.js"></script><script defer src="%s/static/v56122-reprise.js"></script>'
            '<script defer src="%s/static/v56122-conduite.js"></script>') % (
        e(re.sub(r'[^0-9a-f]', '', str(rid or ''))[:32], quote=True), e(prefix, quote=True), e(prefix, quote=True), e(prefix, quote=True), e(prefix, quote=True),
        e(prefix, quote=True))


def page(desk, prefix, shell, csrf, args):
    return shell('Reprise après une nouvelle pièce', page_html(prefix, (args or {}).get('id', '')), prefix, csrf, '/aujourdhui')


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method == 'GET':
        return role in ROLES and route in ROUTES_GET
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


STATUTS = {'reprise_introuvable': '404 Not Found', 'passage_introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'dossier_reserve': '403 Forbidden', 'route_inconnue': '404 Not Found',
           'reprise_close': '409 Conflict', 'conflits_a_trancher': '409 Conflict'}


def api(env, desk, auth, prefix, name, args, method, client=None):
    from .web567 import actor
    try:
        owner, role = actor(env)
        acteur = (owner, role)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_GET + ROUTES_POST else 'route_inconnue')
        if method == 'GET':
            return _out(vue(desk, acteur, args.get('id')))
        from .web440 import check_post
        data = check_post(env, auth)
        rid = data.get('id')
        if route == 'prix':
            return _out(Suite.recalculer(desk, acteur, rid, data, client))
        if route == 'rattacher':
            return _out(rattacher(desk, acteur, rid, data.get('partie', ''), str(data.get('doublon') or '')))
        if route == 'mesurer':
            return _out(relancer(desk, acteur, rid), '202 Accepted')
        if route == 'decider':
            return _out(decider(desk, acteur, rid, data.get('passage'), str(data.get('decision') or ''), data.get('texte', '')))
        if route == 'appliquer':
            return _out(appliquer(desk, acteur, rid, client))
        if route == 'courriel':
            return _out(courriel(desk, acteur, rid, data.get('destinataires', ''), data.get('objet', ''), data.get('corps', '')))
        if route == 'bordereau':
            return _out(bordereau(desk, acteur, rid, str(data.get('cote') or ''), data.get('numero', ''), data.get('titre', '')))
        if route == 'note':
            return _out(note(desk, acteur, rid, client))
        return _out(terminer(desk, acteur, rid, route == 'ecarter', data.get('motif', '')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))

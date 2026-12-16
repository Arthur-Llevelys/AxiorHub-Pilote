"""5.6.121 (lot PS, PS2) : relevé « ce qui part » de chaque envoi à une IA externe, exportable pour l'audit (CSV et PDF), avec empreinte.

Pourquoi un relevé à côté des journaux existants (aucun second registre de pseudonymes) :
- ``pseudo540_log`` (journal des envois, 5.4.0) garde le texte préparé SEPT jours et 200 lignes au plus : c'est un tampon de contrôle,
  pas une conservation d'audit ; il n'est pas modifié. Le relevé reprend sa ligne (``journal``) et son état réel (``noter_etat``) ;
- ``sorties56113`` (journal RGPD des envois) n'écrit JAMAIS de contenu, par construction : il reste tel quel.
Le relevé est écrit au même point unique (``pseudo540.log_transmission``, appelé par ``model.Model._feuille`` pour tout fournisseur
externe, après le masquage) : date, compte, dossier(s), fournisseur, modèle, finalité, **texte effectivement transmis après masquage**,
pièces et leur traitement (``pieces56121``), **entités masquées par catégorie** (nombres seulement, jamais les valeurs réelles : la table
de correspondance reste en mémoire), état réel (préparé, émis, refusé, à vérifier, échec) et empreinte du corps émis. Les masquages
faits sur la page « Masquer une pièce » (``masquer56121``) y sont inscrits aussi (nature ``masquage_local`` : rien n'est parti).
- **Empreinte** : SHA-256 de la forme canonique du relevé (tous ses champs, sauf l'empreinte), recalculée quand l'état réel est noté ;
  ``verifier`` la recalcule (« conforme » ou « modifié depuis l'écriture »).
- **Export** par période ou par dossier : CSV (une ligne par relevé, empreinte comprise) et PDF (texte transmis compris) ; l'export est
  journalisé (audit) avec son empreinte.
- **Conservation** : catégorie « traces des envois externes » du registre (« Données et conservation »), comme le journal des envois.
  Aucune ligne n'est supprimée automatiquement : la page dit combien de relevés dépassent la durée indicative. 5.6.122 (lot IE) : le TEXTE
  transmis n'est copié que si l'administrateur l'a activé (Paramètres › Intelligence artificielle › Confidentialité et secret
  professionnel), avec une durée en jours : à l'échéance, le texte est effacé du relevé (``effacer_textes``), la ligne reste.
- Lecture et export réservés à l'administrateur (le relevé contient le texte masqué de tous les comptes). Une panne du relevé ne bloque ni
  n'ouvre aucun envoi.
"""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape as e
import io
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlencode

from .common import Stop

TABLE = 'releves56121'
SCHEMA = ('CREATE TABLE IF NOT EXISTS releves56121(id INTEGER PRIMARY KEY, at TEXT NOT NULL, nature TEXT NOT NULL DEFAULT \'envoi\', '
          "compte TEXT NOT NULL DEFAULT '', dossiers TEXT NOT NULL DEFAULT '[]', fournisseur TEXT NOT NULL DEFAULT '', modele TEXT NOT NULL DEFAULT '', "
          "finalite TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL DEFAULT '', tronque INTEGER NOT NULL DEFAULT 0, pieces TEXT NOT NULL DEFAULT '[]', "
          "categories TEXT NOT NULL DEFAULT '{}', caracteres INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL DEFAULT 'prepare', code TEXT NOT NULL DEFAULT '', "
          "corps_sha256 TEXT NOT NULL DEFAULT '', corps_octets INTEGER NOT NULL DEFAULT 0, journal INTEGER, empreinte TEXT NOT NULL DEFAULT '');\n"
          'CREATE INDEX IF NOT EXISTS releves56121_at ON releves56121(at);\n'
          'CREATE INDEX IF NOT EXISTS releves56121_journal ON releves56121(journal);\n')
CHAMPS = ('id', 'at', 'nature', 'compte', 'dossiers', 'fournisseur', 'modele', 'finalite', 'texte', 'tronque', 'pieces', 'categories', 'caracteres',
          'etat', 'code', 'corps_sha256', 'corps_octets')
MAX_TEXTE = 300_000
# Export du cabinet (``export5688``) : le relevé se consulte et s'exporte depuis sa page (CSV, PDF, empreinte), comme le journal d'audit.
EXPORT_EXCLUES = (('releves56121', 'Relevé « ce qui part » : il se consulte et s’exporte (CSV, PDF, avec empreinte) depuis la page « Envois vers l’extérieur ».'),)
PAGE = 30
CSV_MAX = 20_000
PDF_MAX = 500
CATEGORIE = 'traces_envois_externes'      # même catégorie de durée que le journal des envois (« Données et conservation »)
NATURES = {'envoi': 'Envoi à une IA externe', 'masquage_local': 'Pièce masquée sur le poste (rien n’est parti)',
           'noms_remis': 'Noms remis dans un Word sur le poste (rien n’est parti)'}
ETATS = {'prepare': 'Préparé, non émis', 'emis': 'Émis', 'refuse': 'Refusé avant l’envoi', 'a_verifier': 'Restitution incomplète : à vérifier',
         'echec': 'Émission tentée, sans réponse exploitable', 'local': 'Traitement local'}
LIBELLES_CATEGORIES = {'PERSONNE': 'Personnes', 'SOCIETE': 'Sociétés', 'ADRESSE': 'Adresses', 'COURRIEL': 'Courriels', 'TELEPHONE': 'Téléphones',
                       'IBAN': 'IBAN', 'NUMERO': 'Numéros', 'DATE_NAISSANCE': 'Dates de naissance', 'REFERENCE': 'Références', 'DOSSIER': 'Dossiers',
                       'CHEMIN': 'Chemins', 'DATE': 'Dates', 'MONTANT': 'Montants', 'LIEU': 'Lieux', 'IDENTIFIANT': 'Identifiants'}
MESSAGES = {
    'releve56121_role': 'Le relevé « ce qui part » est réservé à l’administrateur du cabinet.',
    'releve56121_introuvable': 'Relevé introuvable.',
    'releve56121_filtre': 'Période ou dossier invalide : dates au format AAAA-MM-JJ, référence de dossier sans espace.',
    'releve56121_trop': 'Trop de relevés pour un seul PDF : réduisez la période ou choisissez un dossier (500 relevés au plus par PDF ; le CSV en '
                        'accepte davantage).',
}


def _maintenant():
    return datetime.now(timezone.utc)


def ensure_schema(desk):
    for ligne in SCHEMA.strip().split(';\n'):
        if ligne.strip():
            desk.db.execute(ligne)


def _ouvrir(state_dir):
    db = sqlite3.connect(Path(state_dir) / 'desk.sqlite3', timeout=10)
    for ligne in SCHEMA.strip().split(';\n'):
        if ligne.strip():
            db.execute(ligne)
    return db


# ------------------------------------------------------------------------------------------------ empreinte
def empreinte(ligne):
    """SHA-256 de la forme canonique (champs du relevé dans un ordre fixe, JSON trié) : toute modification d'un champ la change."""
    forme = {k: ligne.get(k) for k in CHAMPS}
    for k in ('dossiers', 'pieces', 'categories'):
        if isinstance(forme.get(k), str):
            try:
                forme[k] = json.loads(forme[k])
            except ValueError:
                pass
    return hashlib.sha256(json.dumps(forme, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str).encode('utf-8')).hexdigest()


def _sceller(db, ident):
    db.row_factory = sqlite3.Row
    r = db.execute('SELECT * FROM releves56121 WHERE id=?', (ident,)).fetchone()
    if r:
        db.execute('UPDATE releves56121 SET empreinte=? WHERE id=?', (empreinte(dict(r)), ident))


# ------------------------------------------------------------------------------------------------ écriture (point unique : pseudo540)
def _contexte():
    compte, dossiers = '', []
    try:
        from .membres5650 import current_author
        compte = str(current_author() or '')
    except Exception:   # noqa: BLE001
        compte = ''
    try:
        from .sorties56113 import _contexte_courant
        dossiers = list(_contexte_courant().get('dossiers') or [])
    except Exception:   # noqa: BLE001
        dossiers = []
    return compte, dossiers


def inscrire(cfg, ps, messages, journal=None):
    """Relevé d'un envoi externe préparé (appelé par ``pseudo540.log_transmission``). Rend l'identifiant, ou None. Ne lève jamais."""
    state = str((cfg or {}).get('state_dir') or '')
    from .pieces56121 import prendre
    pieces = prendre()
    if not state or not Path(state).is_dir():
        return None
    texte = '\n\n'.join('[%s]\n%s' % (m.get('role', ''), m.get('content', '') if isinstance(m.get('content'), str) else json.dumps(m.get('content'), ensure_ascii=False))
                        for m in messages or () if isinstance(m, dict))
    longueur = len(texte)
    try:   # 5.6.122 (lot IE) : copie du texte désactivée par défaut ; activée, elle a une durée fixée par l'administrateur
        from .confidentialite56122 import releve_texte
        copier, jours = releve_texte(cfg)
    except Exception:   # noqa: BLE001 — réglage illisible : la prudence l'emporte (aucune copie)
        copier, jours = False, 0
    if not copier:
        texte = ''
    compte, dossiers = _contexte()
    categories = {str(k): int(v) for k, v in (ps.summary() if ps is not None else {}).items() if int(v or 0)}
    try:
        db = _ouvrir(state)
        try:
            ident = db.execute('INSERT INTO releves56121(at,nature,compte,dossiers,fournisseur,modele,finalite,texte,tronque,pieces,categories,caracteres,etat,journal) '
                               'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                               (_maintenant().isoformat(), 'envoi', compte[:120], json.dumps(sorted(set(dossiers))[:20]),
                                str(cfg.get('provider_id') or cfg.get('id') or cfg.get('provider_type') or '')[:80], str(cfg.get('model') or '')[:120],
                                str(cfg.get('purpose') or '')[:120], texte[:MAX_TEXTE], int(len(texte) > MAX_TEXTE), json.dumps(pieces, ensure_ascii=False),
                                json.dumps(categories, sort_keys=True), longueur, 'prepare', int(journal) if journal else None)).lastrowid
            _sceller(db, ident)
            if copier and jours:
                effacer_textes(db, jours)
            db.commit()
            return ident
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return None


def noter_etat(cfg, journal, etat, recu=None, code=''):
    """État réel (repris de ``pseudo540.noter_etat``) : état, code, empreinte et taille du corps émis ; l'empreinte du relevé est recalculée."""
    state = str((cfg or {}).get('state_dir') or '')
    if not journal or not state or etat not in ETATS:
        return
    try:
        db = _ouvrir(state)
        try:
            ids = [r[0] for r in db.execute('SELECT id FROM releves56121 WHERE journal=? ORDER BY id DESC LIMIT 1', (int(journal),))]
            for ident in ids:
                db.execute('UPDATE releves56121 SET etat=?, code=?, corps_sha256=?, corps_octets=? WHERE id=?',
                           (etat, str(code or '')[:80], str((recu or {}).get('sha256') or ''), int((recu or {}).get('octets') or 0), ident))
                _sceller(db, ident)
            db.commit()
        finally:
            db.close()
    except (sqlite3.Error, OSError, ValueError, TypeError):
        pass


def inscrire_local(desk, nature, compte, dossier, pieces, categories):
    """Masquage ou remise des noms faits sur le poste (page « Masquer une pièce ») : qui, quand, quelle pièce, combien d'éléments par
    catégorie — jamais les valeurs, jamais le texte. Rien n'est parti : fournisseur vide, état « local »."""
    ensure_schema(desk)
    cur = desk.db.execute('INSERT INTO releves56121(at,nature,compte,dossiers,pieces,categories,etat) VALUES(?,?,?,?,?,?,?)',
                          (_maintenant().isoformat(), nature if nature in NATURES else 'masquage_local', str(compte or '')[:120],
                           json.dumps([str(dossier)[:80]] if dossier else []), json.dumps(pieces or [], ensure_ascii=False),
                           json.dumps({str(k): int(v) for k, v in (categories or {}).items() if int(v or 0)}, sort_keys=True), 'local'))
    ident = cur.lastrowid
    r = desk.db.execute('SELECT * FROM releves56121 WHERE id=?', (ident,)).fetchone()
    desk.db.execute('UPDATE releves56121 SET empreinte=? WHERE id=?', (empreinte(dict(r)), ident))
    desk.db.commit()
    return ident


# ------------------------------------------------------------------------------------------------ lecture et filtre
def _filtre(args):
    a = args or {}
    out = {}
    for cle in ('du', 'au'):
        v = str(a.get(cle) or '').strip()
        if v:
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
                raise Stop('releve56121_filtre')
            try:
                datetime.strptime(v, '%Y-%m-%d')
            except ValueError:
                raise Stop('releve56121_filtre') from None
            out[cle] = v
    dossier = str(a.get('dossier') or '').strip()
    if dossier:
        if not re.fullmatch(r'[A-Za-z0-9_.:\-]{1,80}', dossier):
            raise Stop('releve56121_filtre')
        out['dossier'] = dossier
    if str(a.get('nature') or '') in NATURES:
        out['nature'] = str(a['nature'])
    return out


def _requete(f):
    sql, params = [], []
    if 'du' in f:
        sql.append('at>=?')
        params.append(f['du'])
    if 'au' in f:
        sql.append('at<?')
        params.append((datetime.strptime(f['au'], '%Y-%m-%d') + timedelta(days=1)).strftime('%Y-%m-%d'))
    if 'dossier' in f:
        sql.append('dossiers LIKE ?')
        params.append('%' + json.dumps(f['dossier']) + '%')
    if 'nature' in f:
        sql.append('nature=?')
        params.append(f['nature'])
    return (' WHERE ' + ' AND '.join(sql)) if sql else '', params


def _vue(r, texte=False):
    d = dict(r)
    for k, defaut in (('dossiers', []), ('pieces', []), ('categories', {})):
        try:
            d[k] = json.loads(d.get(k) or json.dumps(defaut))
        except ValueError:
            d[k] = defaut
    d['conforme'] = d.get('empreinte') == empreinte(dict(r))
    d['etat_libelle'] = ETATS.get(d.get('etat'), d.get('etat') or '')
    d['nature_libelle'] = NATURES.get(d.get('nature'), d.get('nature') or '')
    if not texte:
        d['apercu'] = (d.get('texte') or '')[:400]
        d.pop('texte', None)
    return d


def liste(desk, args=None, page=1, taille=PAGE):
    ensure_schema(desk)
    f = _filtre(args)
    where, params = _requete(f)
    total = desk.db.execute('SELECT count(*) FROM releves56121' + where, params).fetchone()[0]
    page = max(1, int(page or 1))
    rows = [_vue(r) for r in desk.db.execute('SELECT * FROM releves56121' + where + ' ORDER BY at DESC, id DESC LIMIT ? OFFSET ?',
                                             params + [taille, (page - 1) * taille])]
    return {'filtre': f, 'total': total, 'page': page, 'pages': max(1, (total + taille - 1) // taille), 'releves': rows}


def detail(desk, ident):
    ensure_schema(desk)
    try:
        r = desk.db.execute('SELECT * FROM releves56121 WHERE id=?', (int(ident),)).fetchone()
    except (TypeError, ValueError):
        r = None
    if not r:
        raise Stop('releve56121_introuvable')
    return _vue(r, texte=True)


def verifier(desk, args=None):
    """Relevés dont l'empreinte ne correspond plus (modifiés après l'écriture)."""
    ensure_schema(desk)
    where, params = _requete(_filtre(args))
    modifies = [r['id'] for r in desk.db.execute('SELECT * FROM releves56121' + where, params) if r['empreinte'] != empreinte(dict(r))]
    return {'modifies': modifies}


# ------------------------------------------------------------------------------------------------ libellés (jamais de valeur réelle)
def categories_texte(categories):
    return ', '.join('%s : %d' % (LIBELLES_CATEGORIES.get(k, k.title()), v) for k, v in sorted((categories or {}).items())) or 'aucune'


def pieces_texte(pieces):
    from .pieces56121 import libelle_traitement
    return ' ; '.join('%s — %s' % (p.get('nom', ''), libelle_traitement(p)) for p in pieces or ()) or 'aucune'


def _rangees(desk, args):
    ensure_schema(desk)
    where, params = _requete(_filtre(args))
    return [_vue(r, texte=True) for r in desk.db.execute('SELECT * FROM releves56121' + where + ' ORDER BY at, id LIMIT ?', params + [CSV_MAX])]


def export_csv(desk, args=None):
    """(texte CSV, empreinte de l'export)."""
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=';')
    w.writerow(['id', 'date_utc', 'nature', 'compte', 'dossiers', 'fournisseur', 'modele', 'finalite', 'etat', 'entites_masquees_par_categorie',
                'pieces_et_traitement', 'caracteres', 'texte_transmis_apres_masquage', 'corps_emis_sha256', 'corps_emis_octets', 'empreinte_releve',
                'empreinte_conforme'])
    for r in _rangees(desk, args):
        w.writerow([r['id'], r['at'], r['nature_libelle'], r['compte'], ' '.join(r['dossiers']), r['fournisseur'], r['modele'], r['finalite'],
                    r['etat_libelle'], categories_texte(r['categories']), pieces_texte(r['pieces']), r['caracteres'], r['texte'],
                    r['corps_sha256'], r['corps_octets'], r['empreinte'], 'oui' if r['conforme'] else 'NON'])
    texte = sortie.getvalue()
    return texte, hashlib.sha256(texte.encode('utf-8')).hexdigest()


def export_pdf(desk, args=None):
    """(octets PDF, empreinte de l'export). Texte transmis compris ; 500 relevés au plus."""
    rangees = _rangees(desk, args)
    if len(rangees) > PDF_MAX:
        raise Stop('releve56121_trop')
    f = _filtre(args)
    lignes = ['AxiorHub — Relevé « ce qui part » (envois à une IA externe)',
              'Période : %s au %s ; dossier : %s ; édité le %s (UTC)' % (f.get('du', 'début'), f.get('au', 'aujourd’hui'), f.get('dossier', 'tous'),
                                                                     _maintenant().strftime('%Y-%m-%d %H:%M')),
              'Entités masquées : nombres par catégorie seulement (jamais les valeurs réelles). Empreinte SHA-256 de chaque relevé.', '']
    for r in rangees:
        lignes += ['=' * 90, 'Relevé n° %d — %s — %s' % (r['id'], r['at'][:19].replace('T', ' '), r['nature_libelle']),
                   'Compte : %s ; dossier(s) : %s' % (r['compte'] or 'travail automatique', ', '.join(r['dossiers']) or 'aucun'),
                   'Fournisseur : %s ; modèle : %s ; finalité : %s' % (r['fournisseur'] or '—', r['modele'] or '—', r['finalite'] or '—'),
                   'État : %s%s' % (r['etat_libelle'], (' (%s)' % r['code']) if r['code'] else ''),
                   'Entités masquées : %s' % categories_texte(r['categories']), 'Pièces : %s' % pieces_texte(r['pieces']),
                   'Corps émis : %s (%d octets)' % (r['corps_sha256'] or '—', r['corps_octets'] or 0),
                   'Empreinte du relevé : %s%s' % (r['empreinte'], '' if r['conforme'] else ' — MODIFIÉ DEPUIS L’ÉCRITURE')]
        if r['texte']:
            lignes += ['Texte transmis après masquage%s :' % (' (tronqué)' if r['tronque'] else '')] + r['texte'].splitlines()
        lignes.append('')
    if not rangees:
        lignes.append('Aucun relevé pour ce filtre.')
    from .document_projects import _pdf
    octets = _pdf(lignes)
    return octets, hashlib.sha256(octets).hexdigest()


# ------------------------------------------------------------------------------------------------ conservation
def effacer_textes(db, jours):
    """5.6.122 (lot IE) : efface le TEXTE des relevés plus anciens que la durée fixée par l'administrateur (réglage « Copier le texte
    transmis », qui vaut accord) ; la ligne, ses nombres et ses catégories restent, l'empreinte est recalculée. Rend le nombre de relevés."""
    limite = (_maintenant() - timedelta(days=int(jours))).isoformat()
    ids = [r[0] for r in db.execute("SELECT id FROM releves56121 WHERE at<? AND texte<>''", (limite,))]
    for ident in ids:
        db.execute("UPDATE releves56121 SET texte='', tronque=0 WHERE id=?", (ident,))
        _sceller(db, ident)
    return len(ids)


def au_dela(desk):
    """Relevés plus anciens que la durée indicative de la catégorie (avertissement seulement) ; None sans durée réglée."""
    try:
        from .sorties56113 import duree_indicative
        jours = duree_indicative(desk)
    except Exception:   # noqa: BLE001
        jours = None
    if not jours:
        return None
    ensure_schema(desk)
    return desk.db.execute('SELECT count(*) FROM releves56121 WHERE at<?', ((_maintenant() - timedelta(days=jours)).isoformat(),)).fetchone()[0]


# ------------------------------------------------------------------------------------------------ écran (page « Envois vers l'extérieur »)
def section_html(desk, prefix, args=None):
    args = args or {}
    try:
        j = liste(desk, args, args.get('rpage') or 1)
        erreur = ''
    except Stop as ex:
        j, erreur = liste(desk, {}, 1), MESSAGES.get(str(ex), str(ex))
    f = j['filtre']
    q = {k: v for k, v in f.items()}
    lien = lambda route: prefix + '/api440/m56121/releve/' + route + (('?' + urlencode(q)) if q else '')
    corps = ''.join(
        '<tr data-r121-releve="%d"><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td><code>%s</code>%s</td></tr>' % (
            r['id'], e(r['at'][:19].replace('T', ' ')), e(r['nature_libelle']), e(r['compte'] or 'travail automatique'),
            e(', '.join(r['dossiers']) or '—'), e(' '.join(x for x in (r['fournisseur'], r['modele']) if x) or '—'),
            e(categories_texte(r['categories'])), e(pieces_texte(r['pieces'])), e(r['empreinte'][:16]),
            '' if r['conforme'] else ' <strong class="r121-modifie">modifié</strong>')
        for r in j['releves'])
    reste = au_dela(desk)
    avert = ('<p class="ax-alert" role="status">%d relevé(s) dépassent la durée indicative réglée dans « Données et conservation ». Rien n’est '
             'supprimé automatiquement.</p>' % reste) if reste else ''

    def page_lien(n):
        return prefix + '/envois-externes?' + urlencode(dict(q, rpage=n)) + '#r121-releve'
    pages = ''
    if j['pages'] > 1:
        pages = '<p class="r121-pages">Page %d sur %d %s %s</p>' % (
            j['page'], j['pages'], ('<a href="%s">Précédente</a>' % e(page_lien(j['page'] - 1), quote=True)) if j['page'] > 1 else '',
            ('<a href="%s">Suivante</a>' % e(page_lien(j['page'] + 1), quote=True)) if j['page'] < j['pages'] else '')
    return ('<section class="ax-card r121-releve" id="r121-releve" data-r121-total="%d"><h2>Relevé « ce qui part »</h2>'
            '<p>Pour chaque envoi à une IA externe : date, compte, dossier, fournisseur, modèle, finalité, texte réellement transmis après masquage, '
            'pièces et leur traitement, entités masquées par catégorie (jamais les valeurs réelles), empreinte du relevé. Les masquages faits sur la '
            'page « Masquer une pièce » y figurent aussi (rien n’est parti).</p>%s%s'
            '<form method="get" action="%s#r121-releve" class="r121-filtre" data-r121-filtre><label>Du <input type="date" name="du" value="%s"></label>'
            '<label>Au <input type="date" name="au" value="%s"></label><label>Dossier <input type="text" name="dossier" maxlength="80" value="%s"></label>'
            '<button class="ax-btn ghost" type="submit">Filtrer</button></form>'
            '<p>%d relevé(s). <a class="ax-btn ghost" data-r121-csv href="%s">Exporter en CSV</a> <a class="ax-btn ghost" data-r121-pdf href="%s">Exporter en PDF</a></p>'
            '<div class="r121-tableau"><table><thead><tr><th scope="col">Date (UTC)</th><th scope="col">Nature</th><th scope="col">Compte</th>'
            '<th scope="col">Dossier</th><th scope="col">Fournisseur et modèle</th><th scope="col">Entités masquées</th><th scope="col">Pièces</th>'
            '<th scope="col">Empreinte</th></tr></thead><tbody>%s</tbody></table></div>%s</section>') % (
        j['total'], ('<p class="ax-alert" role="alert">%s</p>' % e(erreur)) if erreur else '', avert, e(prefix + '/envois-externes', quote=True),
        e(f.get('du', ''), quote=True), e(f.get('au', ''), quote=True), e(f.get('dossier', ''), quote=True), j['total'], e(lien('export.csv'), quote=True),
        e(lien('export.pdf'), quote=True), corps or '<tr><td colspan="8">Aucun relevé.</td></tr>', pages)


# ------------------------------------------------------------------------------------------------ routes (administrateur)
PREFIXE = 'm56121/releve/'
LECTURES = ('liste', 'detail', 'export.csv', 'export.pdf', 'verifier')


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    return role == 'administrateur' and method in ('GET', 'HEAD') and reste in LECTURES


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if role != 'administrateur':
            raise Stop('releve56121_role')
        if method not in ('GET', 'HEAD') or reste not in LECTURES:
            raise Stop('releve56121_introuvable')
        if reste == 'liste':
            return _json(liste(desk, args, args.get('page') or 1))
        if reste == 'detail':
            return _json(detail(desk, args.get('id')))
        if reste == 'verifier':
            return _json(verifier(desk, args))
        if reste == 'export.csv':
            texte, sha = export_csv(desk, args)
            desk.audit('releve56121_export', {'par': owner, 'format': 'csv', 'filtre': _filtre(args), 'empreinte': sha})
            return {'status': '200 OK', 'kind': 'text/csv; charset=utf-8', 'body': '﻿' + texte,
                    'headers': [('Content-Disposition', 'attachment; filename="releve-ce-qui-part.csv"'), ('Cache-Control', 'private, no-store'),
                                ('X-AxiorHub-Empreinte', sha)]}
        octets, sha = export_pdf(desk, args)
        desk.audit('releve56121_export', {'par': owner, 'format': 'pdf', 'filtre': _filtre(args), 'empreinte': sha})
        return {'status': '200 OK', 'kind': 'application/pdf', 'body': octets,
                'headers': [('Content-Disposition', 'attachment; filename="releve-ce-qui-part.pdf"'), ('Cache-Control', 'private, no-store'),
                            ('X-AxiorHub-Empreinte', sha)]}
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'releve56121_role': '403 Forbidden', 'releve56121_introuvable': '404 Not Found'}.get(code, '422 Unprocessable Entity')
        return _json({'error': code, 'message': MESSAGES.get(code, code.replace('_', ' '))}, statut)

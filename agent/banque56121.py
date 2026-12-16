"""5.6.121 (lot FA, FA12 et FA7) : relevés bancaires CSV et OFX, rapprochement proposé par le code puis validé par l'avocat, trésorerie par dossier.

Décision de l'avocat (§ 1.5, point 4) : **CSV et OFX** (CAMT.053 non demandé). Le relevé est un fichier que l'avocat exporte de sa banque : aucune
banque n'est contactée, aucun mouvement d'argent n'est fait.

- **Import** : chaque opération garde sa date, son montant (centimes), son libellé, sa référence et l'identifiant de la banque (OFX ``FITID``) ;
  une opération déjà importée (même compte, même empreinte) n'est jamais importée deux fois. Le relevé d'un compte de fonds de tiers (CARPA
  en France, compte en fidéicommis au Québec) est lu à part : il ne règle JAMAIS une facture (au Québec, seul le transfert justifié du relevé
  du fidéicommis le fait).
- **Rapprochement proposé** (code, sans IA) : un crédit est comparé aux factures émises non soldées — AxiorHub (``b53_documents``), projections
  d'Invoice Ninja (``fin_externes5697``) et factures préparées pour Indy (``factures56118``, référence saisie par l'avocat) — selon le montant
  (reste dû exact ou paiement partiel), le numéro de facture lu dans le libellé ou la référence, et la date (jamais avant l'émission). Chaque
  proposition dit pourquoi elle est faite ; une proposition ambiguë (plusieurs factures possibles) n'est jamais choisie seule.
- **Validation** (geste de l'avocat) : facture AxiorHub → règlement enregistré par ``facturation5653.record_payment`` (référence ``BANQUE-…``,
  idempotente) ; facture d'un outil externe (Invoice Ninja, Indy) → **constat local** du règlement (aucune écriture chez l'outil) qui arrête les
  relances. Jamais de règlement présumé ; « Ignorer » garde l'opération dans le relevé.
- **Trésorerie par dossier** : encaissé, facturé non réglé, échu ; fonds de tiers montrés à part (mouvements documentés de ``gestion56109``,
  relevé du fidéicommis au Québec), jamais additionnés aux fonds du cabinet.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import csv
import hashlib
import io
import json
import re
import uuid

from .common import Stop

SCHEMA = '''
CREATE TABLE IF NOT EXISTS fa56121_releves(id TEXT PRIMARY KEY, nom TEXT NOT NULL, format TEXT NOT NULL, compte TEXT NOT NULL, nature_compte TEXT NOT NULL,
  operations INTEGER NOT NULL DEFAULT 0, doublons INTEGER NOT NULL DEFAULT 0, empreinte TEXT NOT NULL, importe_par TEXT NOT NULL, importe_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fa56122_valeurs_source(operation TEXT PRIMARY KEY, date_source TEXT NOT NULL DEFAULT '', montant_source TEXT NOT NULL DEFAULT '',
  avertissements TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS fa56121_operations(id TEXT PRIMARY KEY, releve TEXT NOT NULL, compte TEXT NOT NULL, nature_compte TEXT NOT NULL, jour TEXT NOT NULL,
  montant_cents INTEGER NOT NULL, libelle TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', fitid TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL,
  etat TEXT NOT NULL, cible_source TEXT NOT NULL DEFAULT '', cible_id TEXT NOT NULL DEFAULT '', matter TEXT NOT NULL DEFAULT '', paiement TEXT NOT NULL DEFAULT '',
  decide_par TEXT NOT NULL DEFAULT '', decide_le TEXT NOT NULL DEFAULT '', UNIQUE(compte, empreinte));
CREATE INDEX IF NOT EXISTS fa56121_operations_e ON fa56121_operations(etat, jour);
'''
EXPORT = (('facturation', 'operations_bancaires_importees', 'fa56121_operations', 'desk.sqlite3', 'matter'),
          ('facturation', 'releves_bancaires_importes', 'fa56121_releves', 'desk.sqlite3', None),
          ('facturation', 'valeurs_source_des_operations', 'fa56122_valeurs_source', 'desk.sqlite3', None))   # 5.6.122 (CJ6, R11)
NATURES_COMPTE = {'cabinet': 'Compte du cabinet (honoraires)', 'fonds_tiers': 'Compte de fonds de tiers (CARPA ou fidéicommis)'}
ETATS = {'a_rapprocher': 'À rapprocher', 'rapprochee': 'Rapprochée', 'ignoree': 'Ignorée', 'fonds_tiers': 'Fonds de tiers (non rapprochée)'}
SOURCES = {'b53': 'AxiorHub', 'invoice_ninja': 'Invoice Ninja', 'indy': 'Indy', 'groupe': 'Facturation groupée (plusieurs dossiers)'}
MAX_OCTETS = 2_000_000
MESSAGES = {
    'fa56121_releve_vide': 'Relevé vide ou illisible : aucune opération reconnue (CSV avec date, libellé et montant, ou OFX).',
    'fa56121_releve_trop_gros': 'Relevé trop volumineux (2 Mo au plus) : exportez une période plus courte.',
    'fa56121_releve_format': 'Format non reconnu : seuls le CSV et l’OFX sont pris en charge (le CAMT.053 n’est pas demandé).',
    'fa56121_operation_absente': 'Opération introuvable ou déjà traitée.',
    'fa56121_cible_invalide': 'Cette facture ne peut pas recevoir ce règlement (soldée, montant supérieur au reste dû, date antérieure à l’émission ou dossier non accessible).',
    'fa56121_fonds_tiers': 'Une opération d’un compte de fonds de tiers ne règle pas une facture : au Québec, utilisez le transfert justifié du relevé du fidéicommis ; '
                           'en France, le règlement depuis la CARPA apparaît sur le compte du cabinet.',
}


def _g():
    from . import gestion5697
    return gestion5697


def ensure_schema(desk):
    """Migration additive (CREATE … IF NOT EXISTS), une fois par connexion : la marque est posée sur le bureau (``_fa56121_banque_schema``) et désigne la
    connexion elle-même ; une connexion rouverte (même à la même adresse mémoire) est donc toujours préparée."""
    if getattr(desk, '_fa56121_banque_schema', None) is desk.db:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    try:
        desk._fa56121_banque_schema = desk.db
    except AttributeError:   # bureau sans attribut libre : la migration (idempotente) sera simplement rejouée
        pass


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _texte(v, n=300):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:n]


# ------------------------------------------------------------------------------------------------ lecture des fichiers
def _montant(texte):
    """« 1 234,56 », « -1234.56 », « 1.234,56 », « +12,00 € » → centimes ; ``None`` si illisible."""
    s = str(texte or '').strip().replace(' ', '').replace('\xa0', '').replace(' ', '').replace('€', '').replace('EUR', '').replace('CAD', '').replace('$', '')
    if not s:
        return None
    neg = s.startswith('(') and s.endswith(')')
    s = s.strip('()')
    if ',' in s and '.' in s:
        s = s.replace('.', '').replace(',', '.') if s.rfind(',') > s.rfind('.') else s.replace(',', '')
    else:
        s = s.replace(',', '.')
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    c = int((d * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    return -c if neg else c


def _date(texte):
    s = str(texte or '').strip()
    for motif, ordre in ((r'^(\d{4})-(\d{2})-(\d{2})', 'ymd'), (r'^(\d{2})/(\d{2})/(\d{4})', 'dmy'), (r'^(\d{2})\.(\d{2})\.(\d{4})', 'dmy'),
                         (r'^(\d{2})-(\d{2})-(\d{4})', 'dmy'), (r'^(\d{4})(\d{2})(\d{2})', 'ymd'), (r'^(\d{2})/(\d{2})/(\d{2})$', 'dmy2')):
        m = re.match(motif, s)
        if m:
            a, b, c = m.groups()
            try:
                if ordre == 'ymd':
                    return date(int(a), int(b), int(c)).isoformat()
                if ordre == 'dmy':
                    return date(int(c), int(b), int(a)).isoformat()
                return date(2000 + int(c), int(b), int(a)).isoformat()
            except ValueError:
                return None
    return None


EN_TETES = {'date': ('date', 'date operation', 'date opération', 'date de l\'opération', 'date de operation', 'date comptable', 'booking date', 'date valeur'),
            'libelle': ('libelle', 'libellé', 'libelle operation', 'libellé opération', 'description', 'intitule', 'intitulé', 'detail', 'détail', 'label', 'memo'),
            'montant': ('montant', 'amount', 'montant eur', 'montant (eur)', 'valeur', 'somme'),
            'credit': ('credit', 'crédit', 'credit eur', 'crédit eur', 'credits'), 'debit': ('debit', 'débit', 'debit eur', 'débit eur', 'debits'),
            'reference': ('reference', 'référence', 'ref', 'réf', 'numero', 'numéro', 'reference operation', 'référence opération')}


def _plier(t):
    t = str(t or '').strip().lower().replace('﻿', '')
    return re.sub(r'\s+', ' ', t.replace('é', 'e').replace('è', 'e').replace('ê', 'e').replace('’', "'")).strip(' "')


def lire_csv(texte):
    """Opérations d'un export CSV bancaire (séparateur ; , ou tabulation ; montant unique ou colonnes débit et crédit)."""
    texte = texte.lstrip('﻿')
    lignes = [l for l in texte.splitlines() if l.strip()]
    if not lignes:
        return []
    # Le préambule peut ne contenir aucun séparateur ou contenir celui d'un autre format.
    candidats = []
    pos, debut = None, 0
    for i, ligne in enumerate(lignes[:15]):
        for sep in (';', ',', '\t'):
            if sep in ligne:
                candidats.append((i, sep, next(csv.reader([ligne], delimiter=sep))))
    for i, sep, row in candidats:          # en-tête après quelques lignes d'information (numéro de compte, période)
        cles = [_plier(c) for c in row]
        trouve = {}
        for nom, variantes in EN_TETES.items():
            for j, c in enumerate(cles):
                if c in [_plier(v) for v in variantes] and nom not in trouve:
                    trouve[nom] = j
        if 'date' in trouve and ('montant' in trouve or 'credit' in trouve) and 'libelle' in trouve:
            pos = trouve
            rows = csv.reader(io.StringIO('\n'.join(lignes[i + 1:])), delimiter=sep)
            break
    if pos is None:
        return []
    out = []
    for row in rows:
        def champ(nom):
            j = pos.get(nom)
            return row[j] if j is not None and j < len(row) else ''
        jour = _date(champ('date'))
        if 'montant' in pos:
            montant = _montant(champ('montant'))
        else:
            cr, de = _montant(champ('credit')), _montant(champ('debit'))
            montant = (cr or 0) - abs(de or 0) if (cr is not None or de is not None) else None
        if not jour or montant is None or montant == 0:
            continue
        source = {'date': _texte(champ('date'), 40), 'montant': _texte(champ('montant') if 'montant' in pos else
                  '%s | %s' % (champ('credit'), champ('debit')), 60)}   # 5.6.122 (CJ6, R11) : valeur lue, gardée telle quelle
        out.append({'jour': jour, 'montant_cents': montant, 'libelle': _texte(champ('libelle'), 300), 'reference': _texte(champ('reference'), 120), 'fitid': '',
                    'source': source})
    return out


def _balise(bloc, nom):
    m = re.search(r'<%s>\s*([^<\r\n]*)' % nom, bloc, re.I)
    return m.group(1).strip() if m else ''


def lire_ofx(texte):
    """Opérations d'un fichier OFX 1.x (SGML, balises non fermées) ou 2.x (XML) : ``STMTTRN`` (``DTPOSTED``, ``TRNAMT``, ``FITID``, ``NAME``, ``MEMO``)."""
    out = []
    for bloc in re.findall(r'<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>)', texte, re.S | re.I):
        jour = _date(_balise(bloc, 'DTPOSTED')[:8])
        montant = _montant(_balise(bloc, 'TRNAMT'))
        if not jour or montant is None or montant == 0:
            continue
        nom, memo = _balise(bloc, 'NAME'), _balise(bloc, 'MEMO')
        out.append({'jour': jour, 'montant_cents': montant, 'libelle': _texte(' — '.join(x for x in (nom, memo) if x), 300),
                    'reference': _texte(_balise(bloc, 'CHECKNUM') or _balise(bloc, 'REFNUM'), 120), 'fitid': _texte(_balise(bloc, 'FITID'), 120)})
    return out


def compte_ofx(texte):
    return _texte(_balise(texte, 'ACCTID'), 60)


def lire(texte, nom=''):
    """(format, opérations) ; refus d'un autre format."""
    t = texte.lstrip('﻿').lstrip()
    if t.upper().startswith('OFXHEADER') or '<OFX>' in t.upper()[:4000] or nom.lower().endswith(('.ofx', '.qfx')):
        return 'ofx', lire_ofx(texte)
    if '<Document' in t[:2000] and 'camt.053' in t[:2000]:
        raise Stop('fa56121_releve_format')
    if '.' in nom and not nom.lower().endswith(('.csv', '.txt')):
        raise Stop('fa56121_releve_format')
    return 'csv', lire_csv(texte)


# ------------------------------------------------------------------------------------------------ import
# 5.6.122 (CJ6, R11) : un tableau importé garde sa valeur source et signale ce qui a été interprété. Conception propre (aucun code repris) :
# - date « 03/04/2026 » : si AUCUNE date du relevé n'a un jour supérieur à 12, la convention jour/mois n'est pas démontrée par le fichier ;
#   elle est appliquée (format français) et signalée, jamais tue ;
# - montant « 1.250 » ou « 1,250 » (un seul séparateur suivi de trois chiffres) : millier ou décimale ? lu comme décimale par la règle
#   générale, et signalé ligne par ligne ; « 1 250,50 » et « 1.250,50 » restent sans ambiguïté ;
# - la référence reste du texte (zéros initiaux conservés) ;
# - chaque opération garde sa valeur source (table ``fa56122_valeurs_source``) : le journal des transformations est la paire source / lu.
_AMBIGU_RX = re.compile(r'^[+-]?\(?\d{1,3}[.,]\d{3}\)?(?:(?:€|EUR|CAD|\$))?$')


def ambiguites(ops):
    """Avertissements d'un relevé lu : {'dates': bool, 'montants': [indices], 'messages': [..]} (aucune écriture)."""
    dates_dmy = [o for o in ops if re.match(r'^\d{2}[/.-]\d{2}[/.-]\d{2,4}', str((o.get('source') or {}).get('date') or ''))]
    dates = bool(dates_dmy) and all(int(str(o['source']['date'])[:2]) <= 12 for o in dates_dmy)
    montants = [i for i, o in enumerate(ops)
                if _AMBIGU_RX.match(re.sub(r'[\s\u00a0\u202f]', '', str((o.get('source') or {}).get('montant') or '')))]
    messages = []
    if dates:
        messages.append('Dates ambiguës : aucun jour supérieur à 12 dans ce relevé ; lues au format jour/mois (vérifiez la première et la dernière opération).')
    if montants:
        messages.append('%d montant(s) ambigu(s) (« 1.250 » : millier ou décimale ?) ; lus comme décimale ; valeur source gardée, à vérifier.' % len(montants))
    return {'dates': dates, 'montants': montants, 'messages': messages}


def valeurs_source(desk, operation):
    """Valeur lue dans le fichier et avertissements d'une opération importée ; ``None`` si inconnue (OFX ou import antérieur)."""
    ensure_schema(desk)
    r = desk.db.execute('SELECT date_source, montant_source, avertissements FROM fa56122_valeurs_source WHERE operation=?', (str(operation),)).fetchone()
    if not r:
        return None
    return {'date': r[0], 'montant': r[1], 'avertissements': json.loads(r[2] or '[]')}


def importer(desk, acteur, data):
    """Import d'un relevé (droit « facturation ») : opérations nouvelles seulement ; rien n'est rapproché sans validation."""
    from . import facturation56121 as FA
    FA._schemas(desk)   # noqa: SLF001
    ensure_schema(desk)
    FA._droit(desk, acteur, 'facturation')   # noqa: SLF001
    contenu = str(data.get('contenu') or '')
    if ',' in contenu[:80] and contenu.startswith('data:'):
        import base64
        try:
            contenu = base64.b64decode(contenu.split(',', 1)[1]).decode('utf-8', 'replace')
        except ValueError:
            raise Stop('fa56121_releve_vide') from None
    if len(contenu.encode('utf-8')) > MAX_OCTETS:
        raise Stop('fa56121_releve_trop_gros')
    nom = _texte(data.get('nom'), 120)
    fmt_, ops = lire(contenu, nom)
    if not ops:
        raise Stop('fa56121_releve_vide')
    nature = str(data.get('nature_compte') or 'cabinet')
    if nature not in NATURES_COMPTE:
        nature = 'cabinet'
    compte = _texte(data.get('compte') or (compte_ofx(contenu) if fmt_ == 'ofx' else '') or 'compte principal', 60)
    rid = 'rel-' + uuid.uuid4().hex
    nouveaux = doublons = 0
    amb = ambiguites(ops)
    with _g().transaction(desk):
        for i_o, o in enumerate(ops):
            emp = hashlib.sha256(json.dumps([o['fitid'] or '', o['jour'], o['montant_cents'], '' if o['fitid'] else o['libelle'], o['reference']],
                                            ensure_ascii=False).encode()).hexdigest()
            etat = 'fonds_tiers' if nature == 'fonds_tiers' else 'a_rapprocher'
            op_id = 'op-' + uuid.uuid4().hex
            cur = desk.db.execute('INSERT OR IGNORE INTO fa56121_operations(id,releve,compte,nature_compte,jour,montant_cents,libelle,reference,fitid,empreinte,etat) '
                                  'VALUES(?,?,?,?,?,?,?,?,?,?,?)', (op_id, rid, compte, nature, o['jour'], o['montant_cents'], o['libelle'],
                                                                     o['reference'], o['fitid'], emp, etat))
            if cur.rowcount:
                nouveaux += 1
                if o.get('source'):
                    notes = [n for n, vrai in (('date_ambigue', amb['dates']), ('montant_ambigu', i_o in amb['montants'])) if vrai]
                    desk.db.execute('INSERT OR REPLACE INTO fa56122_valeurs_source(operation,date_source,montant_source,avertissements) VALUES(?,?,?,?)',
                                    (op_id, o['source']['date'], o['source']['montant'], json.dumps(notes)))
            else:
                doublons += 1
        desk.db.execute('INSERT INTO fa56121_releves(id,nom,format,compte,nature_compte,operations,doublons,empreinte,importe_par,importe_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (rid, nom or 'relevé', fmt_, compte, nature, nouveaux, doublons, hashlib.sha256(contenu.encode('utf-8')).hexdigest(), FA._acteur(acteur).compte,   # noqa: SLF001
                         _maintenant()))
    desk.audit('fa56121_releve_importe', {'format': fmt_, 'operations': nouveaux, 'doublons': doublons, 'nature': nature})
    return {'id': rid, 'format': fmt_, 'operations': nouveaux, 'doublons': doublons, 'avertissements': amb['messages'],
            'message': 'Relevé %s importé : %d opération(s) nouvelle(s)%s. Aucun règlement n’est enregistré sans votre validation.%s' % (
                fmt_.upper(), nouveaux, (', %d déjà connue(s)' % doublons) if doublons else '', ''.join(' ' + m for m in amb['messages']))}


# ------------------------------------------------------------------------------------------------ factures ouvertes
def _ouvertes(desk, mids):
    """Factures émises non soldées des dossiers visibles : AxiorHub, projections externes, Indy (référence saisie)."""
    from . import facturation5653 as F
    out = []
    if not mids:
        return out
    marques = ','.join('?' * len(mids))
    for d in desk.db.execute("SELECT id, matter, number, issue_date FROM b53_documents WHERE kind='facture' AND number IS NOT NULL AND matter IN (%s)" % marques, tuple(mids)):
        solde = F.invoice_balance(desk, d['id'])
        av = sum(int(json.loads(a['snapshot_json'])['totaux']['ttc_cents']) for a in desk.db.execute(
            "SELECT snapshot_json FROM b53_documents WHERE kind='avoir' AND origin=? AND number IS NOT NULL", (d['id'],)))
        solde -= av
        if solde > 0:
            out.append({'source': 'b53', 'id': d['id'], 'matter': d['matter'], 'numero': d['number'], 'emise_le': d['issue_date'] or '', 'solde_cents': solde})
    constates = {(r['cible_source'], r['cible_id']): r['s'] for r in desk.db.execute(
        "SELECT cible_source, cible_id, SUM(montant_cents) AS s FROM fa56121_operations WHERE etat='rapprochee' AND cible_source IN ('invoice_ninja','indy') "
        'GROUP BY cible_source, cible_id')}
    try:
        for r in desk.db.execute("SELECT * FROM fin_externes5697 WHERE objet='facture' AND solde_cents>0 AND matter IN (%s)" % marques, tuple(mids)):
            solde = int(r['solde_cents']) - int(constates.get(('invoice_ninja', r['id_externe']), 0))
            if solde > 0:
                out.append({'source': 'invoice_ninja', 'id': r['id_externe'], 'matter': r['matter'], 'numero': r['numero'], 'emise_le': r['jour'] or '', 'solde_cents': solde})
    except Exception:   # noqa: BLE001 — projection jamais initialisée
        pass
    try:
        for r in desk.db.execute('SELECT id, dossier, fiche_json, resultat_json, maj_le FROM factures56118 WHERE dossier IN (%s)' % marques, tuple(mids)):
            fiche, res = json.loads(r['fiche_json'] or '{}'), json.loads(r['resultat_json'] or '{}')
            b = res.get('brouillon') or {}
            if fiche.get('type') != 'facture' or fiche.get('outil') != 'indy' or not b.get('reference'):
                continue
            from .factures56118 import totaux
            ttc = int(totaux(fiche)['ttc_centimes'])
            solde = ttc - int(constates.get(('indy', r['id']), 0))
            if solde > 0:
                out.append({'source': 'indy', 'id': r['id'], 'matter': r['dossier'], 'numero': b['reference'], 'emise_le': str(fiche.get('date') or r['maj_le'])[:10],
                            'solde_cents': solde})
    except Exception:   # noqa: BLE001 — aucune facture préparée pour Indy
        pass
    return out


def _norm(t):
    return re.sub(r'[^A-Z0-9]', '', str(t or '').upper())


def propositions(desk, acteur, op=None, mids=None):
    """Rapprochements proposés par le code pour chaque opération créditrice « à rapprocher » : facture(s) candidate(s), motif, certitude."""
    from . import facturation56121 as FA
    ensure_schema(desk)
    mids = mids if mids is not None else FA._visibles(desk, acteur)   # noqa: SLF001
    factures = _ouvertes(desk, mids)
    sql = "SELECT * FROM fa56121_operations WHERE etat='a_rapprocher' AND montant_cents>0"
    args = ()
    if op:
        sql, args = sql + ' AND id=?', (str(op),)
    out = []
    for o in desk.db.execute(sql + ' ORDER BY jour, id', args).fetchall():
        texte = _norm(o['libelle'] + ' ' + o['reference'])
        cands = []
        for f in factures:
            if f['emise_le'] and o['jour'] < f['emise_le']:
                continue                                       # jamais un règlement antérieur à l'émission
            num = _norm(f['numero'])
            ref = bool(num) and len(num) >= 4 and num in texte
            exact = o['montant_cents'] == f['solde_cents']
            partiel = o['montant_cents'] < f['solde_cents']
            if not (ref or exact):
                continue
            if o['montant_cents'] > f['solde_cents']:
                continue                                       # jamais plus que le reste dû
            score = (2 if ref else 0) + (2 if exact else (1 if partiel and ref else 0))
            motifs = []
            if ref:
                motifs.append('numéro %s lu dans le libellé' % f['numero'])
            if exact:
                motifs.append('montant égal au reste dû')
            elif partiel:
                motifs.append('paiement partiel (reste dû %s)' % FA.fmt(f['solde_cents']))
            motifs.append('date postérieure à l’émission')
            cands.append(dict(f, score=score, motifs=motifs, source_libelle=SOURCES[f['source']]))
        for g in _groupes_ouverts(desk, acteur, mids):                # FA5 : un virement global du client pour un regroupement de factures
            if g['solde_cents'] == o['montant_cents'] and not (g['emise_le'] and o['jour'] < g['emise_le']):
                cands.append(dict(g, score=3, motifs=['montant égal au total restant dû du regroupement (%d factures)' % g['nombre'],
                                                     'date postérieure aux émissions'], source_libelle=SOURCES['groupe']))
        cands.sort(key=lambda c: -c['score'])
        meilleur = cands[0] if cands and (len(cands) == 1 or cands[0]['score'] > cands[1]['score']) else None
        out.append({'operation': dict(o), 'candidats': cands, 'proposition': meilleur,
                    'ambigu': bool(cands) and meilleur is None, 'certitude': 'forte' if meilleur and meilleur['score'] >= 4 else ('moyenne' if meilleur else '')})
    return out


def _groupes_ouverts(desk, acteur, mids):
    """Regroupements (FA5) dont toutes les factures sont émises, visibles, avec un total restant dû positif."""
    from . import facturation56121 as FA
    out = []
    try:
        ids = [r[0] for r in desk.db.execute('SELECT DISTINCT groupe FROM fa56121_groupe_documents')]
    except Exception:   # noqa: BLE001 — aucun regroupement
        return out
    for gid in ids:
        mats = {r[0] for r in desk.db.execute('SELECT matter FROM fa56121_groupe_documents WHERE groupe=?', (gid,))}
        if not mats <= set(mids):
            continue
        try:
            g = FA.groupe(desk, acteur, gid) if acteur else None
        except Stop:
            continue
        if g is None or not g['toutes_emises'] or g['solde_cents'] <= 0:
            continue
        emises = [l for l in g['lignes']]
        out.append({'source': 'groupe', 'id': gid, 'matter': ', '.join(sorted(mats)), 'numero': ' + '.join(l['numero'] for l in emises), 'solde_cents': g['solde_cents'],
                    'emise_le': max((desk.db.execute('SELECT issue_date FROM b53_documents WHERE id=?', (l['document'],)).fetchone()[0] or '') for l in emises),
                    'nombre': len(emises)})
    return out


def rapprochement_en_cours(desk, doc_id):
    """Vrai si une opération importée non encore validée est proposée pour cette facture AxiorHub (relance suspendue : paiement en cours)."""
    ensure_schema(desk)
    if not desk.db.execute("SELECT 1 FROM fa56121_operations WHERE etat='a_rapprocher' AND montant_cents>0 LIMIT 1").fetchone():
        return False
    doc = desk.db.execute('SELECT matter FROM b53_documents WHERE id=?', (str(doc_id),)).fetchone()
    if not doc:
        return False
    for p in propositions(desk, None, mids=[doc['matter']]):
        if p['proposition'] and p['proposition']['source'] == 'b53' and p['proposition']['id'] == str(doc_id):
            return True
    return False


def valider(desk, acteur, data):
    """Validation par l'avocat d'un rapprochement : la facture choisie doit être l'une des candidates (montant ≤ reste dû, date, dossier visible)."""
    from . import facturation5653 as F, facturation56121 as FA
    ensure_schema(desk)
    FA._droit(desk, acteur, 'facturation')   # noqa: SLF001
    FA._valideur(acteur)   # noqa: SLF001
    o = desk.db.execute('SELECT * FROM fa56121_operations WHERE id=?', (str(data.get('operation') or ''),)).fetchone()
    if not o or o['etat'] not in ('a_rapprocher', 'fonds_tiers'):
        raise Stop('fa56121_operation_absente')
    if o['nature_compte'] == 'fonds_tiers':
        raise Stop('fa56121_fonds_tiers')
    source, cible = str(data.get('source') or 'b53'), str(data.get('facture') or '')
    props = propositions(desk, acteur, o['id'])
    cands = props[0]['candidats'] if props else []
    choisie = next((c for c in cands if c['source'] == source and c['id'] == cible), None)
    if not choisie:
        raise Stop('fa56121_cible_invalide')
    a = FA._acteur(acteur)   # noqa: SLF001
    paiement = ''
    if source == 'groupe':                                     # FA5 : règlement global réparti par le code entre les factures du regroupement
        out = FA.repartir_reglement(desk, acteur, {'groupe': cible, 'montant': str(Decimal(o['montant_cents']) / 100), 'jour': o['jour'],
                                                   'reference': 'BANQUE-' + (o['fitid'] or o['id'][3:19])})
        with _g().transaction(desk):
            desk.db.execute("UPDATE fa56121_operations SET etat='rapprochee', cible_source='groupe', cible_id=?, matter=?, decide_par=?, decide_le=? WHERE id=?",
                            (cible, choisie['matter'][:200], a.compte, _maintenant(), o['id']))
        return {'message': out['message'], 'paiement': ''}
    FA._dossier(desk, acteur, choisie['matter'])   # noqa: SLF001
    if source == 'b53':
        ref = 'BANQUE-' + (o['fitid'] or o['id'][3:19])
        d = F.record_payment(desk, a.compte, a.role, cible, str(Decimal(o['montant_cents']) / 100), o['jour'], 'virement', ref[:120])
        paiement = next((p['id'] for p in d['payments'] if (p.get('reference') or '').upper() == ref[:120].upper()), '')
    with _g().transaction(desk):
        desk.db.execute("UPDATE fa56121_operations SET etat='rapprochee', cible_source=?, cible_id=?, matter=?, paiement=?, decide_par=?, decide_le=? WHERE id=?",
                        (source, cible, choisie['matter'], paiement, a.compte, _maintenant(), o['id']))
        _g().journal(desk, choisie['matter'], 'rapprochement', o['id'], 'valide', acteur, '', {}, {'facture': cible, 'source': source, 'montant_cents': o['montant_cents']})
    if source == 'b53':
        msg = 'Règlement de %s enregistré sur la facture %s (relevé du %s).' % (FA.fmt(o['montant_cents']), choisie['numero'], o['jour'])
    else:
        msg = ('Règlement de %s constaté pour la facture %s (%s) : rien n’est écrit chez %s ; enregistrez-le aussi dans l’outil si nécessaire.' % (
            FA.fmt(o['montant_cents']), choisie['numero'], SOURCES[source], SOURCES[source]))
    return {'message': msg, 'paiement': paiement}


def ignorer(desk, acteur, data):
    from . import facturation56121 as FA
    ensure_schema(desk)
    FA._droit(desk, acteur, 'facturation')   # noqa: SLF001
    o = desk.db.execute("SELECT * FROM fa56121_operations WHERE id=? AND etat='a_rapprocher'", (str(data.get('operation') or ''),)).fetchone()
    if not o:
        raise Stop('fa56121_operation_absente')
    desk.db.execute("UPDATE fa56121_operations SET etat='ignoree', decide_par=?, decide_le=? WHERE id=?", (FA._acteur(acteur).compte, _maintenant(), o['id']))   # noqa: SLF001
    desk.db.commit()
    return {'message': 'Opération ignorée : elle reste dans le relevé importé.'}


def operations(desk, etats=None, limite=300):
    ensure_schema(desk)
    sql, args = 'SELECT * FROM fa56121_operations', ()
    if etats:
        sql, args = sql + ' WHERE etat IN (%s)' % ','.join('?' * len(etats)), tuple(etats)
    return [dict(r) for r in desk.db.execute(sql + ' ORDER BY jour DESC, id LIMIT ?', args + (int(limite),))]


# ------------------------------------------------------------------------------------------------ trésorerie par dossier
def tresorerie(desk, acteur):
    """Par dossier visible : encaissé (règlements vérifiés), facturé non réglé, échu ; fonds de tiers à part (jamais additionnés)."""
    from . import facturation56121 as FA, honoraires5697
    from .common import load_matters, matter_display
    FA._schemas(desk)   # noqa: SLF001
    ensure_schema(desk)
    _g().droit(desk, acteur, 'voir_honoraires')
    mids = FA._visibles(desk, acteur)   # noqa: SLF001
    noms = {str(m['id']): matter_display(m) for m in load_matters(desk.c, unfiltered=True)}
    today = FA.aujourdhui(desk).isoformat()
    quebec = False
    try:
        from . import fideicommis56120
        quebec = fideicommis56120.actif(desk)
    except Exception:   # noqa: BLE001
        pass
    lignes = []
    for mid in mids:
        encaisse = int(desk.db.execute('SELECT COALESCE(SUM(p.amount_cents),0) FROM b53_payments p JOIN b53_documents d ON d.id=p.document WHERE p.verified=1 '
                                       'AND d.matter=?', (mid,)).fetchone()[0])
        facts = honoraires5697._factures(desk, [mid]) + honoraires5697._factures_externes(desk, [mid])   # noqa: SLF001
        ouvert = sum(f['solde_cents'] for f in facts if f['solde_cents'] > 0)
        echu = sum(f['solde_cents'] for f in facts if f['solde_cents'] > 0 and f['echeance'] and f['echeance'] < today)
        constate = int(desk.db.execute("SELECT COALESCE(SUM(montant_cents),0) FROM fa56121_operations WHERE etat='rapprochee' AND matter=? AND cible_source<>'b53'",
                                       (mid,)).fetchone()[0])
        tiers, tiers_source = None, ''
        if quebec:
            from . import fideicommis56120
            tiers, tiers_source = fideicommis56120.solde_dossier(desk, mid), 'relevé du fidéicommis'
        else:
            try:
                r = desk.db.execute("SELECT COALESCE(SUM(CASE sens WHEN 'entree' THEN montant_minor ELSE -montant_minor END),0) AS s, COUNT(*) AS n FROM mouvements56109 "
                                    "WHERE matter=? AND nature='fonds_tiers' AND etat='constate'", (mid,)).fetchone()
                if r['n']:
                    tiers, tiers_source = int(r['s']), 'mouvements de fonds de tiers documentés (CARPA)'
            except Exception:   # noqa: BLE001 — registre G09 absent
                pass
        if not (encaisse or ouvert or tiers or constate):
            continue
        lignes.append({'dossier': mid, 'libelle': noms.get(mid, mid), 'encaisse_cents': encaisse, 'constate_externe_cents': constate, 'non_regle_cents': ouvert,
                       'echu_cents': echu, 'fonds_tiers_cents': tiers, 'fonds_tiers_source': tiers_source})
    return {'lignes': lignes, 'fonds_tiers_mention': ('Fonds des clients détenus en fidéicommis : montrés à part, jamais additionnés aux fonds du cabinet.' if quebec else
                                                      'Fonds de tiers (CARPA) : montrés à part quand des mouvements sont documentés, jamais additionnés aux fonds du cabinet.'),
            'calcule_le': _maintenant()}

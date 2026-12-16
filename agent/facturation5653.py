"""5.6.53 (audit 5.6.52, § 4, § 5, § 8, § 9) : registre unique de facturation et d'honoraires.

Un seul registre pour les devis, lettres de mission, conventions, factures et avoirs ; il réutilise les temps validés
(``time500_entries``), le relevé des factures (``fees500_invoices``), les connexions (opérations validées sur fiche) et les modèles.

Chaîne : Préparer → Relire (contrôles) → Approuver une version précise (empreinte) → Émettre (numéro définitif, fichiers) →
Transmettre (une seule route) → Rapprocher (statuts distants) → Encaisser (règlements vérifiés).

Règles :
- Le serveur calcule tous les montants (centimes, ``Decimal``) ; une modification d'un brouillon recalcule tout et invalide
  l'approbation ; aucun numéro fiscal n'est attribué à un aperçu.
- Numérotation unique, chronologique et continue par série (entité, préfixe, année), attribuée sous verrou dans la même transaction
  que l'émission ; un numéro émis n'est jamais réutilisé, même si la publication des fichiers échoue (publication reprise ensuite).
- Réservation anti-double facturation : un temps validé ou une provision ne peut figurer que dans un seul brouillon ou une seule facture.
- Qualification fiscale explicite (``fiscal5653``) : sans régime qualifié, l'émission est bloquée avec la question à trancher.
- Profil « Avocat — secret professionnel » : libellés génériques dans les données structurées ; détail réservé au client.
- Une facture émise n'est jamais écrasée : la correction passe par un avoir lié.
- Dossier FACTURATION : les documents émis, signés et les preuves sont rangés dans le sous-dossier FACTURATION du dossier client.
"""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import PurePosixPath
import re
import secrets

from .common import Stop, clean_path, load_matters, matter_display
from . import fiscal5653 as fiscal
from . import honoraires5653 as fees
from . import modeles5653 as models
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)
from . import taxes_ca56120 as taxes_ca   # 5.6.120 (lot QC) : TPS, TVQ ou TVH selon le lieu de fourniture (cabinet de droit canadien)
from . import fiscal_pack56121 as fpack   # 5.6.121 (lot PF) : régime « sans module fiscal vérifié » (droit du cabinet ni français ni québécois)

KINDS = {'devis': 'Devis', 'lettre_mission': 'Lettre de mission', 'convention': 'Convention d’honoraires', 'facture': 'Facture', 'avoir': 'Avoir'}
INVOICE_TYPES = {'libre': 'Facture d’honoraires', 'provision': 'Facture de provision', 'temps': 'Facture au temps passé', 'solde': 'Facture de solde'}
STATES = {'brouillon': 'Brouillon', 'a_controler': 'À contrôler', 'approuve': 'Approuvé', 'envoye': 'Envoyé', 'accepte': 'Accepté', 'refuse': 'Refusé',
          'expire': 'Expiré', 'en_signature': 'En signature', 'signe': 'Signé', 'remplace': 'Remplacé', 'resilie': 'Résilié', 'emise': 'Émise',
          'transmission_en_cours': 'Transmission en cours', 'deposee': 'Déposée sur la plateforme', 'rejetee': 'Rejetée ou refusée par la plateforme',
          'recue': 'Reçue par le client', 'rectifiee': 'Rectifiée par avoir', 'abandonne': 'Brouillon abandonné'}
PAYMENT_STATES = {'': '—', 'impayee': 'Non réglée', 'partielle': 'Partiellement réglée', 'reglee': 'Réglée'}
EDITABLE = ('brouillon', 'a_controler', 'approuve')
NATURES = {'honoraires': 'Honoraires', 'frais': 'Frais refacturés (soumis à TVA)', 'debours': 'Débours (à qualifier, article 267 du CGI)'}


def _regime_ca(desk):
    """5.6.120 (lot QC) : vrai si les taxes canadiennes s'appliquent aux documents du cabinet — le régime fiscal suit le droit du CABINET
    (fournisseur inscrit), jamais la langue, l'adresse ni le droit du dossier. Sans bureau ou en cas de panne : faux (TVA française, inchangée).
    5.6.121 (lot PF) : droit québécois SEULEMENT ; un cabinet allemand, espagnol, anglais ou américain relève du régime « sans module fiscal
    vérifié » (``_regime_pack``), jamais des taxes canadiennes."""
    if desk is None:
        return False
    try:
        return fpack.regime(desk) == 'ca'
    except Exception:   # noqa: BLE001
        return False


def _regime_pack(desk):
    """5.6.121 (lot PF) : vrai pour un cabinet dont le droit n'est ni le droit français ni le droit québécois (aucun module fiscal vérifié) ;
    sans bureau ou en cas de panne : faux."""
    if desk is None:
        return False
    try:
        return fpack.est_pack(desk)
    except Exception:   # noqa: BLE001
        return False


def natures(desk):
    """5.6.120 (lot QA2) : libellés des natures de ligne selon le profil du cabinet (la facturation suit le droit du cabinet) — « Services
    professionnels », « Frais », « Débours » pour un cabinet québécois ; libellés français inchangés sinon. Les clés ne changent jamais."""
    if juridiction56120.controles_francais(desk):
        return dict(NATURES)
    voc = juridiction56120.vocabulaire(desk)
    return {'honoraires': voc['prestations'], 'frais': 'Frais', 'debours': voc['debours']}
UNITS = {'forfait': 'forfait', 'heure': 'heure', 'unite': 'unité'}
SERIES = {'facture': 'F', 'avoir': 'AV', 'devis': 'D', 'convention': 'C', 'lettre_mission': 'LM'}
TEMPLATE_KIND = {'devis': 'devis', 'lettre_mission': 'lettre_mission', 'facture': 'facture', 'avoir': 'avoir'}
AUTHORITIES = {'interne': 'AxiorHub (numérotation interne)', 'invoice_ninja': 'Invoice Ninja', 'pennylane': 'Pennylane'}
TRANSPORTS = {'aucun': 'Aucun (envoi du PDF au client)', 'superpdp': 'SuperPDP (Factur-X)', 'b2brouter': 'B2Brouter (Factur-X)', 'chorus_pro': 'Chorus Pro'}
QUALIFIED_TRANSPORTS = ('aucun', 'superpdp', 'b2brouter')      # 5.6.70 : B2Brouter importe le Factur-X tel quel ; Chorus Pro : à qualifier
FOLDER = 'FACTURATION'

SCHEMA = '''
CREATE TABLE IF NOT EXISTS b53_entities(id TEXT PRIMARY KEY, identity_json TEXT NOT NULL DEFAULT '{}', fiscal_json TEXT NOT NULL DEFAULT '{}',
  terms_json TEXT NOT NULL DEFAULT '{}', authority TEXT NOT NULL DEFAULT 'interne', transport TEXT NOT NULL DEFAULT 'aucun', version INTEGER NOT NULL DEFAULT 1,
  updated_by TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS b53_clients(matter TEXT PRIMARY KEY, data_json TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  updated_by TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS b53_documents(id TEXT PRIMARY KEY, kind TEXT NOT NULL, subtype TEXT NOT NULL DEFAULT '', matter TEXT NOT NULL, entity TEXT NOT NULL DEFAULT 'cabinet',
  state TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1, number TEXT, series TEXT NOT NULL DEFAULT '', issue_date TEXT NOT NULL DEFAULT '',
  template_id TEXT NOT NULL DEFAULT '', engagement TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL DEFAULT '', snapshot_json TEXT NOT NULL,
  approved_hash TEXT NOT NULL DEFAULT '', approved_by TEXT NOT NULL DEFAULT '', approved_at TEXT NOT NULL DEFAULT '', issue_key TEXT,
  files_json TEXT NOT NULL DEFAULT '{}', files_state TEXT NOT NULL DEFAULT '', checks_json TEXT NOT NULL DEFAULT '{}', delivery_op TEXT NOT NULL DEFAULT '',
  remote_status TEXT NOT NULL DEFAULT '', payment_state TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL,
  request_key TEXT, request_hash TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS b53_documents_number ON b53_documents(entity, series, number);
CREATE UNIQUE INDEX IF NOT EXISTS b53_documents_issue ON b53_documents(issue_key);
CREATE UNIQUE INDEX IF NOT EXISTS b53_documents_request ON b53_documents(created_by, request_key);
CREATE INDEX IF NOT EXISTS b53_documents_matter ON b53_documents(matter, kind, state);
CREATE TABLE IF NOT EXISTS b53_versions(document TEXT NOT NULL, version INTEGER NOT NULL, snapshot_json TEXT NOT NULL, author TEXT NOT NULL, action TEXT NOT NULL,
  at TEXT NOT NULL, PRIMARY KEY(document, version, action));
CREATE TABLE IF NOT EXISTS b53_allocations(source_kind TEXT NOT NULL, source_id TEXT NOT NULL, document TEXT NOT NULL, amount_cents INTEGER NOT NULL,
  state TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(source_kind, source_id));
CREATE TABLE IF NOT EXISTS b53_sequences(entity TEXT NOT NULL, series TEXT NOT NULL, last_number INTEGER NOT NULL, last_date TEXT NOT NULL,
  version INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(entity, series));
CREATE TABLE IF NOT EXISTS b53_events(id INTEGER PRIMARY KEY AUTOINCREMENT, document TEXT NOT NULL, kind TEXT NOT NULL, detail_json TEXT NOT NULL DEFAULT '{}',
  actor TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS b53_payments(id TEXT PRIMARY KEY, document TEXT NOT NULL, amount_cents INTEGER NOT NULL, day TEXT NOT NULL, method TEXT NOT NULL,
  source TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '', verified INTEGER NOT NULL DEFAULT 1, actor TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS b56_issued_files(document TEXT NOT NULL, key TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL,
  data BLOB NOT NULL, created TEXT NOT NULL, PRIMARY KEY(document, key));
CREATE TABLE IF NOT EXISTS b53_suggestions(key TEXT PRIMARY KEY, matter TEXT NOT NULL, kind TEXT NOT NULL, trigger_json TEXT NOT NULL, amount_cents INTEGER,
  state TEXT NOT NULL, until TEXT NOT NULL DEFAULT '', document TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
'''


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _today(desk):
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo(juridiction56120.fuseau(desk))).date()
    except Exception:   # noqa: BLE001
        return date.today()


def _sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')).hexdigest()


def ensure_schema(desk):
    desk.db.executescript(SCHEMA)                             # 5.6.56 (N27) : sans validation implicite dans une transaction
    fees.ensure_schema(desk)
    models.ensure_schema(desk)


def day_value(value, required=True):
    """5.6.56 (N25) : date du calendrier (AAAA-MM-JJ) réellement existante ; le 31 février est refusé, jamais « corrigé »."""
    v = str(value or '').strip()
    if not v:
        if required:
            raise Stop('date_invalide')
        return ''
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
        raise Stop('date_invalide')
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise Stop('date_invalide') from None


IBAN_LENGTHS = {'FR': 27, 'MC': 27, 'BE': 16, 'LU': 20, 'DE': 22, 'ES': 24, 'IT': 27, 'CH': 21, 'GB': 22, 'NL': 18, 'PT': 25, 'IE': 22, 'AT': 20, 'FI': 18}


def iban_ok(value):
    """5.6.56 (N12) : forme, longueur du pays et clé MOD 97 (ISO 13616). Une clé juste ne prouve pas la titularité du compte."""
    s = re.sub(r'\s+', '', str(value or '')).upper()
    if not re.fullmatch(r'[A-Z]{2}\d{2}[A-Z0-9]{10,30}', s):
        return False
    if IBAN_LENGTHS.get(s[:2]) and len(s) != IBAN_LENGTHS[s[:2]]:
        return False
    return int(''.join(str(ord(c) - 55) if c.isalpha() else c for c in s[4:] + s[:4])) % 97 == 1


def luhn_ok(digits):
    """Clé de Luhn des SIREN et SIRET (contrôle indicatif : quelques établissements publics y font exception)."""
    d = re.sub(r'\s+', '', str(digits or ''))
    if not d.isdigit():
        return False
    total = 0
    for i, c in enumerate(reversed(d)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _event(desk, doc_id, kind, detail=None, actor=''):
    desk.db.execute('INSERT INTO b53_events(document,kind,detail_json,actor,at) VALUES(?,?,?,?,?)',
                    (doc_id, kind, json.dumps(detail or {}, ensure_ascii=False, default=str)[:4000], actor, _now()))


# ------------------------------------------------------------------------------------------------ droits
def _require(desk, actor, role, right):
    if role == 'administrateur':
        return
    from .membres5650 import effective_rights
    try:
        rights = effective_rights(desk.c['state_dir'], actor, role)
    except Stop:
        raise Stop('controle_acces_indisponible') from None
    if not rights.get(right):
        raise Stop('role_insuffisant')


def _matter(desk, mid):
    from .membres5650 import viewer_hidden
    if str(mid) in (viewer_hidden() or frozenset()):
        raise Stop('dossier_reserve')
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(mid)), None)
    if not m:
        raise Stop('dossier_absent')
    return m


# ------------------------------------------------------------------------------------------------ cabinet émetteur
def entity(desk, eid='cabinet'):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM b53_entities WHERE id=?', (eid,)).fetchone()
    if not row:
        return {'id': eid, 'identite': {}, 'fiscal': {}, 'conditions': {'delai_paiement_jours': 30, 'modalites': 'Virement bancaire',
                                                                       'escompte': 'Pas d’escompte pour paiement anticipé.'},
                'autorite': 'interne', 'transport': 'aucun', 'version': 0}
    return {'id': row['id'], 'identite': json.loads(row['identity_json']), 'fiscal': json.loads(row['fiscal_json']), 'conditions': json.loads(row['terms_json']),
            'autorite': row['authority'], 'transport': row['transport'], 'version': row['version']}


IDENTITY_FIELDS = ('nom', 'barreau', 'adresse_ligne1', 'code_postal', 'ville', 'pays', 'siren', 'siret', 'tva', 'email', 'telephone', 'iban', 'beneficiaire',
                   'banque')   # 5.6.121 (lot PF) : coordonnées bancaires en clair (régime « sans module » : ni IBAN imposé, ni format national)


def save_entity(desk, actor, role, data):
    """Fiche du cabinet émetteur (identité, régime fiscal QUALIFIÉ, conditions, outil de référence, trajet) : droit « réglages »."""
    _require(desk, actor, role, 'reglages')
    cur = entity(desk)
    ident = dict(cur['identite'])
    for k in IDENTITY_FIELDS:
        if k in data:
            ident[k] = re.sub(r'\s+', ' ', str(data[k] or '')).strip()[:200]
    if ident.get('siren') and not re.fullmatch(r'\d{9}', ident['siren'].replace(' ', '')):
        raise Stop('siren_invalide')
    if ident.get('siret') and not re.fullmatch(r'\d{14}', ident['siret'].replace(' ', '')):
        raise Stop('siret_invalide')
    if ident.get('iban') and not iban_ok(ident['iban']):        # 5.6.56 (N12) : longueur du pays et clé MOD 97
        raise Stop('iban_invalide')
    fis = dict(cur['fiscal'])
    if 'regime_cabinet' in data:
        if data['regime_cabinet'] not in ('', 'normal', 'franchise'):
            raise Stop('regime_tva_invalide')
        fis['regime_cabinet'] = data['regime_cabinet']
        fis['qualifie_par'], fis['qualifie_le'] = actor, _now()
    for k in ('justification_franchise', 'taux_defaut', 'categorie_entreprise'):
        if k in data:
            fis[k] = str(data[k] or '').strip()[:400]
    if 'tva_sur_debits' in data:
        fis['tva_sur_debits'] = data['tva_sur_debits'] in (True, 'true', 'on', '1')
    pack = _regime_pack(desk)
    if pack:                                                   # 5.6.121 (lot PF) : taxe des documents (pack ou cabinet)
        fpack.lire_reglage(data, fis, actor, _now())
    terms = dict(cur['conditions'])
    if 'delai_paiement_jours' in data:
        days = int(fees.dec(data['delai_paiement_jours'], 'delai'))
        if not 0 <= days <= (fpack.DELAI_MAXI if pack else 60):
            raise Stop('delai_paiement_invalide')              # délai légal maximal entre professionnels (L441-10, droit français seulement)
        terms['delai_paiement_jours'] = days
    for k in ('modalites', 'escompte'):
        if k in data:
            terms[k] = str(data[k] or '').strip()[:300]
    authority = data.get('autorite', cur['autorite'])
    transport = data.get('transport', cur['transport'])
    if authority not in AUTHORITIES:
        raise Stop('autorite_facturation_invalide')
    if transport not in TRANSPORTS or (pack and transport not in fpack.TRANSPORTS and transport != cur['transport']):
        raise Stop('trajet_facturation_invalide')              # 5.6.121 (lot PF) : aucune plateforme française proposée hors droit français
    now = _now()
    if cur['version']:
        c = desk.db.execute('UPDATE b53_entities SET identity_json=?,fiscal_json=?,terms_json=?,authority=?,transport=?,version=version+1,updated_by=?,updated=? '
                            'WHERE id=? AND version=?', (json.dumps(ident, ensure_ascii=False), json.dumps(fis, ensure_ascii=False), json.dumps(terms, ensure_ascii=False),
                                                       authority, transport, actor, now, cur['id'], int(data.get('version') or cur['version'])))
        if not c.rowcount:
            raise Stop('version_en_conflit')
    else:
        desk.db.execute('INSERT INTO b53_entities(id,identity_json,fiscal_json,terms_json,authority,transport,updated_by,updated) VALUES(?,?,?,?,?,?,?,?)',
                        (cur['id'], json.dumps(ident, ensure_ascii=False), json.dumps(fis, ensure_ascii=False), json.dumps(terms, ensure_ascii=False), authority,
                         transport, actor, now))
    desk.db.commit()
    return entity(desk)


def emission_obligation(ent):
    """Calendrier d'émission selon la catégorie RÉELLE du cabinet (DGFiP) ; la réception concerne tous les assujettis depuis le 1er
    septembre 2026."""
    cat = (ent.get('fiscal') or {}).get('categorie_entreprise') or ''
    if cat in ('ge', 'eti'):
        return 'Émission électronique obligatoire depuis le 1er septembre 2026 (grande entreprise ou ETI).'
    if cat in ('pme', 'micro'):
        return 'Émission électronique obligatoire à partir du 1er septembre 2027 (PME ou micro-entreprise) ; réception depuis le 1er septembre 2026.'
    return 'Catégorie du cabinet à indiquer (micro, PME, ETI, grande entreprise) : elle fixe la date d’obligation d’émission.'


# ------------------------------------------------------------------------------------------------ client cocontractant
def client(desk, mid):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM b53_clients WHERE matter=?', (str(mid),)).fetchone()
    if row:
        return {**json.loads(row['data_json']), 'source': row['source'], 'version': row['version']}
    m = _matter(desk, mid)
    # 5.6.120 (lot QC) : aucun pays présumé pour un cabinet canadien (le lieu de fourniture ne se déduit jamais du cabinet)
    return {'nom': str(m.get('client_name') or ''), 'kind': '', 'country': '' if (_regime_ca(desk) or _regime_pack(desk)) else 'FR', 'source': 'nom du dossier (à compléter)',
            'version': 0}


CLIENT_FIELDS = ('nom', 'kind', 'adresse_ligne1', 'code_postal', 'ville', 'country', 'siren', 'siret', 'vat_number', 'email', 'representant', 'qualite_representant',
                 'payeur')


def save_client(desk, actor, role, mid, data):
    """Client cocontractant du dossier (qualité, adresse, identifiants VÉRIFIÉS) ; un particulier n'a jamais de SIREN fabriqué."""
    _require(desk, actor, role, 'facturation')
    _matter(desk, mid)
    cur = client(desk, mid)
    out = {k: cur.get(k, '') for k in CLIENT_FIELDS}
    for k in CLIENT_FIELDS:
        if k in data:
            out[k] = re.sub(r'\s+', ' ', str(data[k] or '')).strip()[:200]
    if out['kind'] and out['kind'] not in fiscal.CLIENT_KINDS:
        raise Stop('qualite_client_invalide')
    if out['kind'] == 'consommateur' and (out.get('siren') or out.get('siret')):
        raise Stop('siren_particulier_refuse')
    if out.get('siren') and not re.fullmatch(r'\d{9}', out['siren'].replace(' ', '')):
        raise Stop('siren_invalide')
    out['country'] = (out.get('country') or ('' if (_regime_ca(desk) or _regime_pack(desk)) else 'FR')).upper()[:2]   # 5.6.120 (lot QC) : aucun pays présumé (Canada)
    # 5.6.120 (lot QC) : province de l'adresse du client (lieu de fourniture des taxes canadiennes) ; saisie, jamais déduite
    prov = str(data.get('province', cur.get('province') or '') or '').strip().upper()
    if prov:
        from .identites56120 import PROVINCES
        if prov not in PROVINCES:
            raise Stop('taxes56120_province_client_invalide')
        out['province'] = prov
    source = str(data.get('source') or cur.get('source') or 'saisie de l’avocat')[:200]
    now = _now()
    if cur.get('version'):
        c = desk.db.execute('UPDATE b53_clients SET data_json=?,source=?,version=version+1,updated_by=?,updated=? WHERE matter=? AND version=?',
                            (json.dumps(out, ensure_ascii=False), source, actor, now, str(mid), int(data.get('version') or cur['version'])))
        if not c.rowcount:
            raise Stop('version_en_conflit')
    else:
        desk.db.execute('INSERT INTO b53_clients(matter,data_json,source,updated_by,updated) VALUES(?,?,?,?,?)', (str(mid), json.dumps(out, ensure_ascii=False), source,
                                                                                                              actor, now))
    desk.db.commit()
    return client(desk, mid)


def lookup_siren(desk, actor, role, mid, query):
    """Rapprochement public (API Recherche d'entreprises) : résultats PROPOSÉS ; un homonyme ou un écart reste une décision de l'avocat."""
    _require(desk, actor, role, 'facturation')
    _matter(desk, mid)
    from . import connexions5652 as cx
    q = str(query or '').strip()[:120]
    params = {'siren': q} if re.fullmatch(r'\d{9}', q.replace(' ', '')) else {'query': q}
    out = cx.call_tool(desk, actor, role, 'entreprise.rechercher', params, mid)
    rows = (out.get('resultat') or {}).get('resultats') or []
    return {'source': out['source'], 'date': out['date_lecture'], 'resultats': rows[:5],
            'note': 'Données d’annuaire : à confirmer ; elles ne prouvent ni le pouvoir de signer ni la qualité de payeur.'}


# ------------------------------------------------------------------------------------------------ calcul d'un instantané
def _line(raw, n):
    nature = raw.get('nature') or 'honoraires'
    if nature not in NATURES:
        raise Stop('nature_ligne_invalide')
    unit = raw.get('unite') or 'forfait'
    if unit not in UNITS:
        raise Stop('unite_ligne_invalide')
    qty = fees.dec(raw.get('quantite') if raw.get('quantite') not in (None, '') else '1', 'quantite')
    if qty <= 0 or qty.as_tuple().exponent < -6:
        raise Stop('quantite_invalide')
    if raw.get('prix_unitaire_ht_cents') is not None:
        unit_cents = int(raw['prix_unitaire_ht_cents'])
    else:
        unit_cents = fees.cents(fees.dec(raw.get('prix_unitaire_ht'), 'prix_unitaire'))
    if unit_cents < 0:
        raise Stop('prix_unitaire_invalide')
    amount = int((Decimal(unit_cents) * qty).quantize(Decimal('1'), rounding='ROUND_HALF_UP'))
    label = re.sub(r'\s+', ' ', str(raw.get('libelle') or '')).strip()[:300]
    if not label:
        raise Stop('libelle_ligne_requis')
    out = {'id': str(raw.get('id') or 'L%d' % n), 'nature': nature, 'libelle': label, 'quantite': format(qty.normalize(), 'f'), 'unite': unit,
           'prix_unitaire_ht_cents': unit_cents, 'montant_ht_cents': amount, 'periode': str(raw.get('periode') or '')[:60],
           'sources': raw.get('sources') if isinstance(raw.get('sources'), list) else []}
    if raw.get('taux_tva') not in (None, ''):
        out['taux_tva'] = str(fees.dec(raw['taux_tva'], 'taux_tva'))
    if raw.get('traitement_taxes') in taxes_ca.TRAITEMENTS:   # 5.6.120 (lot QC) : débours qualifié par l'avocat (taxable ou non)
        out['traitement_taxes'] = raw['traitement_taxes']
    return out


def _est_ca(desk, snap):
    """5.6.120 (lot QC) : régime d'un instantané — avoir d'une facture canadienne (contexte figé) ou français (figé), sinon le cabinet."""
    if snap.get('taxes_ca_fige'):
        return True
    if snap.get('fiscal_fige') == 'fr' or snap.get('pack_fige'):
        return False
    return _regime_ca(desk)


def _est_pack(desk, snap):
    """5.6.121 (lot PF) : régime d'un instantané — avoir d'une facture du régime « sans module » (taxe figée), sinon le cabinet ; un avoir d'une
    facture française ou canadienne garde son régime."""
    if snap.get('pack_fige'):
        return True
    if snap.get('taxes_ca_fige') or snap.get('fiscal_fige') == 'fr':
        return False
    return _regime_pack(desk)


def _fiscal_ca(desk, snap, lines, cli, matter, jour=None):
    """5.6.120 (lot QC) : profil fiscal canadien et ventilation (``taxes_ca56120``) ; un avoir reprend le contexte et la date de sa facture."""
    fige = snap.get('taxes_ca_fige') or {}
    if fige.get('contexte'):
        ctx = {**fige['contexte'], 'inscriptions': dict(fige.get('inscriptions') or {})}
        j = fige.get('jour') or jour or _today(desk).isoformat()
    else:
        ctx = taxes_ca.contexte(desk, matter, cli, snap.get('lieu_fourniture'))
        j = jour or _today(desk).isoformat()
    res = taxes_ca.calculer(desk, lines, ctx, j)
    return taxes_ca.fiscal_de(res), taxes_ca.ventilation(res)


def compute(snap, ent, cli, desk=None, matter=None, jour=None):
    """Recalcul intégral : lignes, qualification fiscale, ventilation de TVA, déjà réglé et net à payer (aucun total saisi à la main).
    5.6.120 (lot QC) : ``desk`` donné et cabinet de droit canadien → TPS, TVQ ou TVH selon le lieu de fourniture de la facture, aux taux datés
    du jour ``jour`` (date de la facture, sinon aujourd'hui) ; sans ``desk`` ou cabinet français : TVA française, inchangée."""
    lines = [_line(l, i + 1) for i, l in enumerate(snap.get('lignes') or [])]
    if desk is not None and _est_pack(desk, snap):              # 5.6.121 (lot PF) : une taxe, celle du pack ou du cabinet, annoncée non relue
        fis, breakdown = fpack.calculer(desk, ent, snap, lines)
    elif desk is not None and _est_ca(desk, snap):
        fis, breakdown = _fiscal_ca(desk, snap, lines, cli, matter, jour)
    else:
        fis = fiscal.qualify(ent, cli, snap.get('choix_fiscal') or {})
        breakdown = fiscal.vat_breakdown(lines, fis) if lines else []
    ht = sum(l['montant_ht_cents'] for l in lines)
    tva = sum(v['tva_cents'] for v in breakdown)
    prepaid = sum(int(i.get('montant_ttc_cents') or 0) for i in snap.get('imputations') or [])
    snap = {**snap, 'lignes': lines, 'fiscal': fis}
    snap['totaux'] = {'ht_cents': ht, 'tva_cents': tva, 'ttc_cents': ht + tva, 'ventilation': breakdown, 'deja_regle_cents': prepaid,
                      'net_a_payer_cents': ht + tva - prepaid}
    return snap


# ------------------------------------------------------------------------------------------------ documents
def _row(desk, doc_id):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM b53_documents WHERE id=?', (str(doc_id or ''),)).fetchone()
    if not row:
        raise Stop('document_financier_absent')
    _matter(desk, row['matter'])                               # dossier RÉEL de l'objet contrôlé (réservé = refus)
    return row


def get(desk, doc_id):
    row = _row(desk, doc_id)
    d = dict(row)
    d['snapshot'] = json.loads(d.pop('snapshot_json'))
    d['files'] = json.loads(d.pop('files_json') or '{}')
    d['checks'] = json.loads(d.pop('checks_json') or '{}')
    d['state_label'] = STATES.get(d['state'], d['state'])
    d['payment_label'] = PAYMENT_STATES.get(d['payment_state'], d['payment_state'])
    d['kind_label'] = KINDS.get(d['kind'], d['kind'])
    d['payments'] = [dict(r) for r in desk.db.execute('SELECT * FROM b53_payments WHERE document=? ORDER BY day', (d['id'],))]
    d['events'] = [dict(r) for r in desk.db.execute('SELECT * FROM b53_events WHERE document=? ORDER BY id DESC LIMIT 30', (d['id'],))]
    return d


def _confidential_terms(desk, m):
    """Termes à ne jamais voir dans les données structurées (profil secret professionnel) : dossier, adversaires, nom long du dossier."""
    terms = {str(m.get('id') or ''), str(matter_display(m))}
    try:
        from .dossiers5632 import adverse_parties
        terms.update(adverse_parties(desk, m['id']))
    except Exception:   # noqa: BLE001
        pass
    client_name = str(m.get('client_name') or '').lower()
    return sorted({t for t in terms if t and len(t) > 3 and t.lower() != client_name})


def prepare(desk, actor, role, kind, mid, data, request_key=''):
    """Nouveau brouillon (aucun numéro fiscal) à partir du dossier, du calcul retenu, des temps validés ou de la convention."""
    _require(desk, actor, role, 'facturation')
    ensure_schema(desk)
    if kind not in KINDS:
        raise Stop('type_document_financier_invalide')
    m = _matter(desk, mid)
    key = str(request_key or '')
    if key and not re.fullmatch(r'[A-Za-z0-9-]{8,80}', key):
        raise Stop('identifiant_requete_invalide')
    content_hash = _sha({'k': kind, 'm': mid, 'd': data})
    if key:
        old = desk.db.execute('SELECT * FROM b53_documents WHERE created_by=? AND request_key=?', (actor, key)).fetchone()
        if old:
            if old['request_hash'] != content_hash:
                raise Stop('cle_idempotence_deja_utilisee')
            return get(desk, old['id'])
    ent, cli = entity(desk), client(desk, mid)
    subtype = str(data.get('sous_type') or ('libre' if kind == 'facture' else ''))
    if kind == 'facture' and subtype not in INVOICE_TYPES:
        raise Stop('type_facture_invalide')
    if kind == 'convention':
        subtype = 'temps' if str(data.get('mode') or '') == 'temps' else 'forfait'
    snap = {'kind': kind, 'sous_type': subtype, 'lignes': [], 'textes': {}, 'imputations': [], 'choix_fiscal': {}, 'profil_secret': True,
            'reference_convention': None, 'dates': {'prestation': str(data.get('date_prestation') or '')[:10], 'echeance': ''}}
    for k in ('mission', 'perimetre_inclus', 'perimetre_exclu', 'hypotheses', 'livrables', 'phases', 'echeancier', 'objectif_et_hypotheses', 'calendrier',
              'detail_client_autorise', 'budget_et_plafond', 'frais_debours_previsibles'):
        if data.get(k):
            snap['textes'][k] = str(data[k])[:4000]
    sources = []
    est = None
    if data.get('estimation'):
        est = fees.get_estimate(desk, str(data['estimation']))
        if est['matter'] != str(mid):
            raise Stop('estimation_absente')
        if est['state'] not in ('retenue', 'signee') and kind in ('convention', 'lettre_mission'):
            raise Stop('estimation_a_retenir')
        sources.append({'type': 'estimation', 'id': est['id'], 'version': est['version']})
    conv = _active_convention(desk, mid)
    if conv:
        snap['reference_convention'] = {'id': conv['id'], 'numero': conv['number'] or '', 'version': conv['version']}
    if kind in ('devis', 'convention', 'lettre_mission') and est:
        origine = (est.get('inputs') or {}).get('origine_forfait')
        if isinstance(origine, dict) and origine.get('type') == 'catalogue':   # 5.6.122 : prestation du cabinet : pièces attendues, périmètre,
            from .catalogue56109 import textes_pour_document                    # report et résiliation de la version publiée (saisie de l'avocat prioritaire)
            for k, val in textes_pour_document(desk, origine.get('offre_id'), origine.get('offre_version')).items():
                if not str(snap['textes'].get(k) or '').strip():
                    snap['textes'][k] = val[:4000]
        amount = est['retained_cents'] if est['retained_cents'] is not None else est['proposed_cents']
        snap['lignes'] = [{'nature': 'honoraires', 'libelle': 'Honoraires — %s' % (snap['textes'].get('mission') or 'mission convenue'), 'quantite': '1',
                           'unite': 'forfait', 'prix_unitaire_ht_cents': amount, 'sources': [sources[-1]]}]
        snap['textes'].setdefault('perimetre_inclus', '\n'.join('— ' + l['libelle_client'] for l in est['result']['lignes'] if l['statut'] == 'inclus'))
        opts = [l for l in est['result']['lignes'] if l['statut'] == 'option']
        if opts:
            snap['textes'].setdefault('options_chiffrees', '\n'.join('— %s : %s HT' % (l['libelle_client'], fees.fmt(l['montant_ht_cents'])) for l in opts))
        snap['textes'].setdefault('provision', '%s %% (%s HT)' % (est['result']['provision_pct'], fees.fmt(fees.provision(amount, est['result']['provision_pct']))))
        snap['estimation'] = {'id': est['id'], 'propose_cents': est['proposed_cents'], 'retenu_cents': est['retained_cents'], 'moteur': est['engine_version']}
    if kind == 'facture' and subtype == 'temps':
        entries = billable_time(desk, mid)
        if data.get('personne') is not None:                  # 5.6.88 : facture limitée aux temps d'une personne
            entries = [x for x in entries if (x.get('author') or '') == str(data['personne'])]
        chosen = set(data.get('temps') or [e['id'] for e in entries])
        from .gestion56109 import quantite_heures              # 5.6.109 (G01) : quantité à 6 décimales, ligne = montant du temps validé
        for e in entries:
            if e['id'] in chosen:
                snap['lignes'].append({'nature': 'honoraires', 'libelle': e['label'] or 'Diligences', 'quantite': str(quantite_heures(e['minutes'])),
                                       'unite': 'heure', 'prix_unitaire_ht_cents': e['rate_cents'], 'periode': e['day'],
                                       'sources': [{'type': 'temps', 'id': e['id'], 'auteur': e.get('author') or ''}]})
        if not snap['lignes']:
            raise Stop('aucun_temps_a_facturer')
    if kind == 'facture' and subtype == 'provision':
        if not conv:
            raise Stop('convention_requise_pour_provision')
        pct = str(data.get('provision_pct') or (conv['snapshot'].get('provision_pct') if conv else '') or fees.settings(desk)['provision_pct'])
        base = conv['snapshot']['totaux']['ht_cents'] if conv else 0
        snap['lignes'] = [{'nature': 'honoraires', 'libelle': 'Provision sur honoraires (%s %% de la convention)' % pct, 'quantite': '1', 'unite': 'forfait',
                           'prix_unitaire_ht_cents': fees.provision(base, pct), 'sources': [{'type': 'provision', 'id': conv['id'] + ':' + pct}]}]
        snap['provision_pct'] = pct
    if kind == 'facture' and subtype == 'solde':
        if not conv:
            raise Stop('convention_requise_pour_solde')
        snap['lignes'] = [{'nature': 'honoraires', 'libelle': 'Honoraires convenus — solde', 'quantite': '1', 'unite': 'forfait',
                           'prix_unitaire_ht_cents': conv['snapshot']['totaux']['ht_cents'], 'sources': [{'type': 'solde', 'id': conv['id']}]}]
        # 5.6.56 (N19) : toute provision ÉMISE est imputée, qu'elle soit réglée ou non (sinon la même part d'honoraires restait due
        # deux fois) ; le reste dû sur la provision demeure sur la facture de provision. Les avoirs déjà émis sur une provision sont déduits.
        snap['imputations'] = [{'facture_id': p['id'], 'numero': p['number'], 'montant_ttc_cents': p['imputable_ttc_cents'],
                                'regle_cents': p['regle_cents'], 'etat_reglement': p['payment_state']}
                               for p in _invoiced_provisions(desk, mid) if p['imputable_ttc_cents'] > 0]
    for l in data.get('lignes') or []:
        snap['lignes'].append(l)
    if kind == 'convention' and est:
        snap['provision_pct'] = est['result']['provision_pct']
    snap['termes_confidentiels'] = _confidential_terms(desk, m)
    snap = compute(snap, ent, cli, desk=desk, matter=mid)
    template = (taxes_modele(desk, kind) if _regime_ca(desk) else (fpack.modele(desk, kind) if _regime_pack(desk) else None)) or models.default_for(
        desk, TEMPLATE_KIND.get(kind) or ('convention_temps' if subtype == 'temps' else 'convention_forfait'))
    doc_id = 'fin-' + secrets.token_hex(9)                    # 5.6.54 : identifiant technique unique (pas d'horodatage à la seconde)
    now = _now()
    desk.db.execute('INSERT INTO b53_documents(id,kind,subtype,matter,state,snapshot_json,template_id,engagement,created_by,created,updated,request_key,request_hash) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (doc_id, kind, subtype, str(mid), 'brouillon', json.dumps(snap, ensure_ascii=False), template['id'],
                                                         (conv or {}).get('id', ''), actor, now, now, key or None, content_hash if key else ''))
    try:
        _reserve(desk, doc_id, snap)
    except Stop:
        desk.db.rollback()
        raise
    desk.db.execute('INSERT INTO b53_versions(document,version,snapshot_json,author,action,at) VALUES(?,?,?,?,?,?)',
                    (doc_id, 1, json.dumps(snap, ensure_ascii=False), actor, 'creation', now))
    _event(desk, doc_id, 'preparation', {'kind': kind, 'sous_type': subtype, 'sources': sources}, actor)
    desk.db.commit()
    return get(desk, doc_id)


def _reserve(desk, doc_id, snap):
    """Réservation atomique des sources facturées (temps, provision, solde) : une source ne peut figurer que dans un seul document."""
    if snap['kind'] not in ('facture',):
        return
    desk.db.execute("DELETE FROM b53_allocations WHERE document=? AND state='reserve'", (doc_id,))
    for l in snap['lignes']:
        for s in l.get('sources') or []:
            if s.get('type') not in ('temps', 'provision', 'solde', 'frais', 'jalon'):   # 5.6.97 (lot gestion) : frais et jalons validés
                continue
            held = desk.db.execute('SELECT document,state FROM b53_allocations WHERE source_kind=? AND source_id=?', (s['type'], s['id'])).fetchone()
            if held and held['document'] != doc_id:
                raise Stop('diligence_deja_reservee')
            if s['type'] == 'temps':
                from .facturation569 import _billed_entries
                try:
                    m = desk.db.execute('SELECT matter FROM time500_entries WHERE id=?', (s['id'],)).fetchone()
                    if m and s['id'] in _billed_entries(desk, m['matter']):
                        raise Stop('diligence_deja_facturee_invoice_ninja')
                except Stop:
                    raise
                except Exception:   # noqa: BLE001 — registre Invoice Ninja absent
                    pass
            desk.db.execute('INSERT OR REPLACE INTO b53_allocations(source_kind,source_id,document,amount_cents,state,created) VALUES(?,?,?,?,?,?)',
                            (s['type'], s['id'], doc_id, l['montant_ht_cents'], 'reserve', _now()))


def billable_time(desk, mid):
    """Temps VALIDÉS du dossier non encore réservés ni facturés (ici ou dans Invoice Ninja)."""
    ensure_schema(desk)
    try:
        rows = [dict(r) for r in desk.db.execute('SELECT * FROM time500_entries WHERE matter=? ORDER BY day', (str(mid),))]
    except Exception:   # noqa: BLE001 — module temps pas encore initialisé
        return []
    held = {r[0] for r in desk.db.execute("SELECT source_id FROM b53_allocations WHERE source_kind='temps'")}
    try:
        from .facturation569 import _billed_entries
        held |= set(_billed_entries(desk, mid))
    except Exception:   # noqa: BLE001
        pass
    return [r for r in rows if r['id'] not in held]


def _active_convention(desk, mid):
    for r in desk.db.execute("SELECT id FROM b53_documents WHERE matter=? AND kind IN ('convention','lettre_mission') AND state IN ('signe','approuve','envoye',"
                             "'en_signature') ORDER BY CASE state WHEN 'signe' THEN 0 ELSE 1 END, updated DESC LIMIT 1", (str(mid),)):
        return get(desk, r['id'])
    return None


def convention_qualifiee(desk, doc_id):
    """5.6.109 (G02) : qualification d'une convention ou lettre de mission — état, version, périmètre, preuve. ``_active_convention`` retient
    aussi « approuvé », « envoyé », « en signature » : ce n'est pas une preuve d'engagement. « signee » exige l'état ``signe`` ET la preuve
    enregistrée par l'avocat (événement ``etat_signe``) ; sinon « envoyee », « approuvee » ou « autre »."""
    d = get(desk, doc_id)
    if d['kind'] not in ('convention', 'lettre_mission'):
        raise Stop('document_financier_absent')
    preuve = ''
    for ev in desk.db.execute("SELECT detail_json FROM b53_events WHERE document=? AND kind='etat_signe' ORDER BY id DESC LIMIT 1", (d['id'],)):
        preuve = str(json.loads(ev['detail_json'] or '{}').get('preuve') or '').strip()
    if d['state'] == 'signe' and preuve:
        etat = 'signee'
    elif d['state'] in ('envoye', 'en_signature', 'signe'):
        etat = 'envoyee'                                       # « signé » sans preuve enregistrée : jamais présenté comme signé
    elif d['state'] == 'approuve':
        etat = 'approuvee'
    else:
        etat = 'autre'
    snap = d['snapshot']
    return {'id': d['id'], 'matter': d['matter'], 'numero': d['number'] or '', 'version': d['version'], 'etat_registre': d['state'], 'etat': etat,
            'preuve': preuve, 'perimetre': (snap.get('textes') or {}).get('perimetre_inclus', ''), 'montant_ht_cents': (snap.get('totaux') or {}).get('ht_cents'),
            'libelle': STATES.get(d['state'], d['state'])}


def _credited(desk, origin_id, exclude=''):
    """Montants (HT, TTC) déjà rectifiés par des avoirs ÉMIS sur une facture."""
    ht = ttc = 0
    for r in desk.db.execute("SELECT snapshot_json FROM b53_documents WHERE kind='avoir' AND origin=? AND number IS NOT NULL AND id<>?",
                             (str(origin_id), str(exclude or ''))):
        t = json.loads(r['snapshot_json'])['totaux']
        ht, ttc = ht + int(t['ht_cents']), ttc + int(t['ttc_cents'])
    return ht, ttc


def _invoiced_provisions(desk, mid):
    """5.6.56 (N19) : provisions émises du dossier, avec le montant imputable (TTC émis moins avoirs) et les règlements reçus."""
    out = []
    for r in desk.db.execute("SELECT id FROM b53_documents WHERE matter=? AND kind='facture' AND subtype='provision' AND number IS NOT NULL", (str(mid),)):
        d = get(desk, r['id'])
        _, credited = _credited(desk, d['id'])
        d['imputable_ttc_cents'] = int(d['snapshot']['totaux']['ttc_cents']) - credited
        d['regle_cents'] = sum(int(p['amount_cents']) for p in d['payments'] if p['verified'])
        out.append(d)
    return out


def _paid_provisions(desk, mid):
    """Compatibilité : provisions émises et entièrement réglées."""
    return [d for d in _invoiced_provisions(desk, mid) if d['payment_state'] == 'reglee']


def update(desk, actor, role, doc_id, changes, version):
    """Édition d'un brouillon sur sa version : recalcul intégral, approbation invalidée, contrôles relancés."""
    _require(desk, actor, role, 'facturation')
    row = _row(desk, doc_id)
    if row['state'] not in EDITABLE:
        raise Stop('document_emis_non_modifiable')
    snap = json.loads(row['snapshot_json'])
    if 'lignes' in changes:
        if not isinstance(changes['lignes'], list) or len(changes['lignes']) > 200:
            raise Stop('lignes_invalides')
        snap['lignes'] = changes['lignes']
    for k, v in (changes.get('textes') or {}).items():
        snap['textes'][str(k)[:60]] = str(v)[:4000]
    if 'choix_fiscal' in changes and isinstance(changes['choix_fiscal'], dict):
        snap['choix_fiscal'] = {k: v for k, v in changes['choix_fiscal'].items() if k in ('regime', 'taux', 'confirme', 'fondement', 'mention', 'categorie')}
    if 'lieu_fourniture' in changes and isinstance(changes['lieu_fourniture'], dict):   # 5.6.120 (lot QC) : choix de l'avocat pour cette facture
        snap['lieu_fourniture'] = taxes_ca.choix_depuis_formulaire({'lieu_' + k: v for k, v in changes['lieu_fourniture'].items()})
    if 'dates' in changes and isinstance(changes['dates'], dict):
        for k in ('prestation', 'echeance', 'validite'):
            if k in changes['dates']:
                snap['dates'][k] = day_value(str(changes['dates'][k] or '')[:10], required=False)   # 5.6.56 (N25)
    if 'profil_secret' in changes:
        snap['profil_secret'] = changes['profil_secret'] not in (False, 'false', '0', 'off')
    if 'template_id' in changes:
        t = models.get(desk, str(changes['template_id']))
        if t['kind'] not in (TEMPLATE_KIND.get(row['kind']), 'convention_forfait', 'convention_temps') or (row['kind'] != 'convention' and t['kind'] != TEMPLATE_KIND.get(row['kind'])):
            raise Stop('type_modele_invalide')
        desk.db.execute('UPDATE b53_documents SET template_id=? WHERE id=?', (t['id'], doc_id))
    snap = compute(snap, entity(desk), client(desk, row['matter']), desk=desk, matter=row['matter'])
    now = _now()
    cur = desk.db.execute("UPDATE b53_documents SET snapshot_json=?,state='brouillon',approved_hash='',approved_by='',approved_at='',checks_json='{}',"
                          "version=version+1,updated=? WHERE id=? AND version=?", (json.dumps(snap, ensure_ascii=False), now, doc_id, int(version)))
    if not cur.rowcount:
        desk.db.rollback()
        raise Stop('version_en_conflit')
    try:
        _reserve(desk, doc_id, snap)
    except Stop:
        desk.db.rollback()
        raise
    desk.db.execute('INSERT INTO b53_versions(document,version,snapshot_json,author,action,at) VALUES(?,?,?,?,?,?)',
                    (doc_id, int(version) + 1, json.dumps(snap, ensure_ascii=False), actor, 'modification', now))
    _event(desk, doc_id, 'modification', {'approbation': 'invalidee' if row['approved_hash'] else ''}, actor)
    desk.db.commit()
    return get(desk, doc_id)


def recalculate_drafts(desk, actor, role, mid):
    """5.6.56 (audit 5.6.55, § 7.3) : après modification du client, les brouillons du dossier sont recalculés (nouvelle version,
    approbation périmée, contrôles refaits) ; le changement de TVA et de total est rendu à l'écran. Les documents émis ne changent pas."""
    _require(desk, actor, role, 'facturation')
    out = []
    for r in desk.db.execute("SELECT id,version,kind,snapshot_json FROM b53_documents WHERE matter=? AND state IN ('brouillon','a_controler','approuve') "
                             "AND number IS NULL", (str(mid),)).fetchall():
        before = json.loads(r['snapshot_json'])['totaux']
        try:
            d = update(desk, actor, role, r['id'], {}, r['version'])
        except Stop:
            continue
        after = d['snapshot']['totaux']
        out.append({'id': r['id'], 'libelle': KINDS.get(r['kind'], r['kind']), 'tva_avant': before['tva_cents'], 'tva_apres': after['tva_cents'],
                    'ttc_avant': before['ttc_cents'], 'ttc_apres': after['ttc_cents'], 'change': before != after})
    return out


def abandon(desk, actor, role, doc_id, version):
    """Brouillon abandonné (jamais supprimé) ; ses réservations sont libérées. Un document émis ne s'abandonne pas : avoir."""
    _require(desk, actor, role, 'facturation')
    row = _row(desk, doc_id)
    if row['number'] and row['kind'] in ('facture', 'avoir'):
        raise Stop('document_emis_non_modifiable')
    cur = desk.db.execute("UPDATE b53_documents SET state='abandonne',version=version+1,updated=? WHERE id=? AND version=?", (_now(), doc_id, int(version)))
    if not cur.rowcount:
        raise Stop('version_en_conflit')
    desk.db.execute("DELETE FROM b53_allocations WHERE document=? AND state='reserve'", (doc_id,))
    _event(desk, doc_id, 'abandon', {}, actor)
    desk.db.commit()
    return get(desk, doc_id)


# ------------------------------------------------------------------------------------------------ rendu et contrôles
def _values(desk, d, ent, cli, number='', issue_date=''):
    """Variables des modèles résolues par le SERVEUR (fiche cabinet, client, calcul) ; une valeur absente reste à compléter."""
    snap, ident = d['snapshot'], ent['identite']
    t, fis = snap['totaux'], snap['fiscal']
    m = _matter(desk, d['matter'])
    addr = ' '.join(x for x in (ident.get('adresse_ligne1'), ident.get('code_postal'), ident.get('ville')) if x)
    caddr = ' '.join(x for x in (cli.get('adresse_ligne1'), cli.get('code_postal'), cli.get('ville')) if x)
    terms = ent['conditions']
    issue = issue_date or ''
    due = snap['dates'].get('echeance') or ''
    if not due and issue:
        due = (date.fromisoformat(issue) + timedelta(days=int(terms.get('delai_paiement_jours') or 30))).isoformat()
    vent = '; '.join('%s : base %s, TVA %s' % ('taux %s %%' % v['taux'] if v['categorie'] == 'S' else 'catégorie %s' % v['categorie'], fees.fmt(v['base_ht_cents']),
                                                 fees.fmt(v['tva_cents'])) for v in t['ventilation'])
    conv = snap.get('reference_convention') or {}
    v = {'cabinet_identite': ident.get('nom'), 'barreau': ident.get('barreau'), 'cabinet_adresse': addr, 'cabinet_siren': ident.get('siren'),
         'cabinet_siret': ident.get('siret'), 'cabinet_tva': ident.get('tva') or ('non assujetti (franchise)' if fis['regime'] == 'franchise' else None),
         'cabinet_contact': ' · '.join(x for x in (ident.get('email'), ident.get('telephone')) if x), 'logo': '',
         'client_identite': cli.get('nom'), 'client_adresse': caddr, 'representant_client': cli.get('representant') or '',
         'client_siren_si_applicable': cli.get('siren') or ('sans objet (particulier)' if cli.get('kind') == 'consommateur' else None),
         'client_tva_si_applicable': cli.get('vat_number') or ('sans objet' if fis['perimetre'] in ('b2c', 'b2b_fr', 'public') else None),
         'reference_dossier': matter_display(m), 'reference_client_visible': str(m.get('id')), 'reference_convention': conv.get('numero') or ('sans convention' if d['kind'] == 'devis' else 'non enregistrée'
                                                                                         if d['kind'] in ('facture', 'avoir') else None),
         'categorie_operation': fiscal.operation_category(snap['lignes']), 'adresse_livraison_si_applicable': '',
         'numero_facture': number or None, 'numero_devis': number or None, 'numero_avoir': number or None,
         'date_emission': issue or None, 'date_devis': issue or _today(desk).isoformat(), 'date_document': _today(desk).isoformat(),
         'date_prestation': snap['dates'].get('prestation') or issue or None, 'date_echeance': due or None,
         'date_validite': snap['dates'].get('validite') or (_today(desk) + timedelta(days=30)).isoformat(),
         'total_ht': fees.fmt(t['ht_cents']), 'total_ttc': fees.fmt(t['ttc_cents']), 'ventilation_tva': vent or None, 'net_a_payer': fees.fmt(t['net_a_payer_cents']),
         'devise': 'EUR', 'mentions_tva': fis['mention'] or ('TVA au taux de %s %%.' % fis['taux'] if fis['regime'] == 'normal' else None),
         'remises_et_majorations': '', 'debours_qualifies': 'aucun' if not any(l['nature'] == 'debours' for l in snap['lignes']) else None,
         'imputation_acomptes_factures': '; '.join('Provision %s facturée, déduite : %s TTC' % (i['numero'], fees.fmt(i['montant_ttc_cents']))
                                                   for i in snap['imputations']) or '',
         'references_factures_anterieures': '', 'detail_client_autorise': snap['textes'].get('detail_client_autorise', ''),
         'modalites_paiement': terms.get('modalites'), 'beneficiaire': ident.get('beneficiaire') or ident.get('nom'), 'iban': ident.get('iban'),
         'conditions_escompte': terms.get('escompte'), 'clause_retard_adaptee_client': fiscal.late_payment_clause(fis['perimetre']),
         'delai_paiement': '%s jours' % terms.get('delai_paiement_jours', 30),
         'mission': snap['textes'].get('mission'), 'perimetre_inclus': snap['textes'].get('perimetre_inclus'), 'perimetre_exclu': snap['textes'].get('perimetre_exclu') or 'néant',
         'hypotheses': snap['textes'].get('hypotheses') or snap['textes'].get('objectif_et_hypotheses'), 'objectif_et_hypotheses': snap['textes'].get('objectif_et_hypotheses') or snap['textes'].get('hypotheses'),
         'livrables': snap['textes'].get('livrables'), 'phases': snap['textes'].get('phases') or 'phase unique', 'echeancier': snap['textes'].get('echeancier'),
         'calendrier': snap['textes'].get('calendrier'), 'budget_et_plafond': snap['textes'].get('budget_et_plafond'),
         'frais_debours_previsibles': snap['textes'].get('frais_debours_previsibles') or 'frais de tiers refacturés sur justificatif',
         'options_chiffrees': snap['textes'].get('options_chiffrees') or 'aucune', 'provision': snap['textes'].get('provision'),
         'forfait_ht': fees.fmt(t['ht_cents']), 'forfait_ttc': fees.fmt(t['ttc_cents']), 'mode_honoraires': {'forfait': 'Forfait', 'temps': 'Au temps passé'}.get(d['subtype'], 'Forfait'),
         'clause_resultat_si_convenue': 'Aucun honoraire de résultat n’est convenu.', 'version_convention': str(d['version']),
         'information_mediation_consommateur': '' if fis['perimetre'] != 'b2c' else None,
         'information_consommateur_si_applicable': '' if fis['perimetre'] != 'b2c' else None,
         'information_retractation_si_applicable': '' if fis['perimetre'] != 'b2c' else None,
         'signataire_avocat': ident.get('nom'), 'signature_avocat': '', 'signataire_client': cli.get('representant') or cli.get('nom'),
         'qualite_signataire': cli.get('qualite_representant') or ('client' if cli.get('kind') == 'consommateur' else None),
         'date_acceptation': '', 'signature_client': '', 'pied_de_page': '%s %s' % (KINDS.get(d['kind'], ''), number or 'brouillon')}
    for k in ('elements_attendus', 'seuil_depenses', 'modalites_fin_mission', 'demarches_amiables', 'version_cgh', 'annexes_identifiees', 'clause_outils_ia_validee',
              'prix_par_phase', 'taux_horaire_ht', 'facture_origine', 'motif_avoir', 'imputation_avoir', 'contexte_valide', 'objectif_client'):
        v.setdefault(k, snap['textes'].get(k))
    for k, val in (snap.get('textes') or {}).items():
        if v.get(k) in (None, '') and val not in (None, ''):
            v[k] = val
    ca = _est_ca(desk, snap) and d['kind'] in ('facture', 'avoir')
    if ca:                                                     # 5.6.120 (lot QC) : facture canadienne (CAD, TPS/TVQ/TVH, mentions québécoises)
        v.update(_valeurs_ca(desk, d, ent, cli, number))
    pk = _est_pack(desk, snap)
    if pk:                                                     # 5.6.121 (lot PF) : devise du profil, taxe du pack ou du cabinet, aucune mention d'un pays
        v.update(fpack.valeurs_communes(desk, snap))
        if d['kind'] in ('facture', 'avoir'):
            v.update(fpack.valeurs(desk, d, ent, cli, number))
        for k in fpack.VIDES:                                  # identifiants et mentions français : jamais exigés pour ce droit
            if v.get(k) is None:
                v[k] = ''
    for k in ('date_emission', 'date_devis', 'date_document', 'date_prestation', 'date_echeance', 'date_validite', 'date_acceptation'):
        if isinstance(v.get(k), str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}', v[k]):
            if ca or pk:                                       # 5.6.120 (lot QC) : date non ambiguë (AAAA-MM-JJ au Canada) ; 5.6.121 : format du profil
                from .identites56120 import date_affichee
                from .profil56120 import locale as _locale
                v[k] = date_affichee(v[k], _locale(desk))
            else:
                v[k] = '%s/%s/%s' % (v[k][8:10], v[k][5:7], v[k][:4])     # dates lisibles dans le document ; le XML garde le format normalisé
    v['_vides_permis'] = ('logo', 'remises_et_majorations', 'adresse_livraison_si_applicable', 'imputation_acomptes_factures', 'references_factures_anterieures',
                          'detail_client_autorise', 'signature_avocat', 'signature_client', 'date_acceptation', 'information_mediation_consommateur',
                          'information_consommateur_si_applicable', 'information_retractation_si_applicable', 'representant_client') + (VIDES_CA if ca else ()) + (
                          fpack.VIDES if pk else ())
    return v


# 5.6.120 (lot QC) : variables de la facture canadienne (modèle « Facture (Québec) ») qui peuvent rester vides sans bloquer
VIDES_CA = ('cabinet_identifiants', 'facture_origine_si_applicable', 'client_identifiants', 'client_inscriptions', 'coordonnees_bancaires',
            'avances_fideicommis', 'mentions_taxes')
INTERETS_CA = ('Intérêts sur un compte en souffrance : seuls ceux convenus par écrit peuvent être exigés, outre l’intérêt légal (Code de déontologie '
               'des avocats, art. 103).')


def _montant_ca(desk, cents):
    from .profil56120 import montant
    return montant(desk, cents)


def taxes_modele(desk, kind):
    """5.6.120 (lot QC) : modèle d'une facture ou d'une note de crédit d'un cabinet canadien — celui choisi par le cabinet, sinon le modèle
    « Facture (Québec) » (taxes canadiennes, CAD, numéros TPS et TVQ). ``None`` pour les autres documents."""
    if kind not in ('facture', 'avoir'):
        return None
    items = models.listing(desk, kind)
    chosen = (desk.settings('modeles5653:choix', {}) or {}).get(kind)
    for t in items:
        if t['id'] == chosen:
            return t
    return next((t for t in items if t.get('territoire') == 'CA-QC'), None)


def _gel_ca(desk, d):
    """5.6.120 (lot QC) : éléments canadiens figés à l'émission (le document émis ne dépend plus du profil courant)."""
    from . import profil56120 as P
    pc = P.profil_cabinet(desk)
    out = {'devise': P.devise(desk), 'locale': P.locale(desk), 'banque': pc.get('banque') or {}, 'banque_titulaire': pc.get('banque_titulaire') or '',
           'identifiants': [{'type': x.get('type'), 'valeur': x.get('valeur'), 'organisme': x.get('organisme')} for x in pc.get('identifiants') or []],
           'client_identifiants': [{'type': x.get('type'), 'valeur': x.get('valeur'), 'organisme': x.get('organisme')}
                                   for x in P.profil_dossier(desk, d['matter']).get('client_identifiants') or []]}
    try:
        from . import fideicommis56120
        out['avances_cents'] = fideicommis56120.solde_dossier(desk, d['matter'])
    except Exception:   # noqa: BLE001 — relevé indisponible : aucune mention
        out['avances_cents'] = 0
    return out


def _idents_texte(lignes):
    from .identites56120 import IDENTIFIANTS
    return ' · '.join('%s %s (%s)' % (IDENTIFIANTS.get(x.get('type'), {}).get('libelle', x.get('type') or ''), x.get('valeur') or '', x.get('organisme') or '')
                      for x in lignes or [] if x.get('valeur'))


def _valeurs_ca(desk, d, ent, cli, number):
    """5.6.120 (lot QC) : montants en CAD (fr-CA ou en-CA), numéros d'inscription TPS/TVQ, lieu de fourniture et son motif, taxes ventilées,
    débours, mentions, coordonnées bancaires canadiennes (aucun IBAN), avances en fidéicommis NON déduites. Document émis : valeurs figées."""
    from .identites56120 import montant, numero_taxe_canadien
    snap = d['snapshot']
    t, fis = snap['totaux'], snap['fiscal']
    tc = fis.get('taxes_ca') or {}
    gel = (snap.get('emis') or {}).get('ca') or _gel_ca(desk, d)

    def money(c):
        return montant(c, gel['devise'], gel['locale'])
    ins = tc.get('inscriptions') or {}
    ctx = tc.get('contexte') or {}
    taxes_l = tc.get('taxes') or []
    vent = '; '.join('%s %s %% sur %s : %s' % (x['code'], x['taux'].replace('.', ','), money(x['base_cents']), money(x['montant_cents'])) for x in taxes_l)
    if not vent and not fis.get('bloquants'):
        vent = 'Aucune taxe perçue.'
    petit = bool(ctx.get('petit_fournisseur'))
    sans = 'non inscrit (petit fournisseur)' if petit else 'sans objet'
    debours = [l for l in snap['lignes'] if l['nature'] == 'debours']
    nt = sum(l['montant_ht_cents'] for l in debours if l.get('traitement_taxes') != 'taxable')
    tx = sum(l['montant_ht_cents'] for l in debours if l.get('traitement_taxes') == 'taxable')
    banque = gel.get('banque') or {}
    avance = int(gel.get('avances_cents') or 0)
    numero_client = str(cli.get('vat_number') or '')
    return {
        'titre_document': 'NOTE DE CRÉDIT' if d['kind'] == 'avoir' else 'FACTURE', 'numero_document': number or None,
        'cabinet_tps': ins.get('tps') or ins.get('tvh') or (sans if not taxes_l and not fis.get('bloquants') else None),
        'cabinet_tvq': ins.get('tvq') or (sans if not any(x['code'] == 'TVQ' for x in taxes_l) and not fis.get('bloquants') else None),
        'cabinet_identifiants': _idents_texte(gel.get('identifiants')), 'client_identifiants': _idents_texte(gel.get('client_identifiants')),
        'client_inscriptions': ('N° d’inscription aux taxes du client : %s' % numero_client) if numero_taxe_canadien(numero_client) else '',
        'lieu_fourniture': (tc.get('lieu') or {}).get('motif') or None, 'ventilation_taxes': vent or None, 'ventilation_tva': vent or None,
        'mentions_taxes': ' '.join(tc.get('mentions') or []), 'mentions_tva': ' '.join(tc.get('mentions') or []) or vent or None,
        'debours_ca': 'aucun' if not debours else '; '.join(x for x in (('non taxables : %s' % money(nt)) if nt else '',
                                                                         ('taxables : %s' % money(tx)) if tx else '') if x),
        'total_ht': money(t['ht_cents']), 'total_ttc': money(t['ttc_cents']), 'net_a_payer': money(t['net_a_payer_cents']),
        'forfait_ht': money(t['ht_cents']), 'forfait_ttc': money(t['ttc_cents']), 'devise': gel['devise'],
        'imputation_acomptes_factures': '; '.join('Facture %s déduite : %s' % (i['numero'], money(i['montant_ttc_cents'])) for i in snap['imputations']) or '',
        'coordonnees_bancaires': ('transit %s, institution %s, compte %s%s' % (banque['transit'], banque['institution'], banque['compte'],
                                                                              (' — titulaire : %s' % gel['banque_titulaire']) if gel.get('banque_titulaire') else '')
                                  if banque.get('compte') else ''),
        'avances_fideicommis': ('Sommes détenues en fidéicommis pour ce dossier : %s. Elles ne sont pas déduites de cette facture : elles ne lui sont '
                                'appliquées que par un transfert enregistré, que nous vous indiquons.' % money(avance)) if avance > 0 else '',
        'interets_retard': snap['textes'].get('interets_retard') or INTERETS_CA,
        'facture_origine_si_applicable': ('Rectifie la facture %s.' % snap['textes']['facture_origine']) if d['kind'] == 'avoir' and snap['textes'].get(
            'facture_origine') else '',
        'clause_retard_adaptee_client': snap['textes'].get('interets_retard') or INTERETS_CA,
    }


def render_inputs(desk, d):
    """5.6.56 (audit 5.6.55, N17) : entrées du rendu. Brouillon = fiches de travail actuelles ; document ÉMIS = paquet d'émission
    figé (émetteur, client, conditions, profil fiscal du cabinet), jamais le profil courant. Un ancien document dont le paquet ne
    contient pas les conditions est rendu avec les conditions actuelles et signalé comme reconstruction partielle."""
    ent = entity(desk)
    em = (d.get('snapshot') or {}).get('emis') or {}
    if d.get('number') and em and d.get('kind') in ('facture', 'avoir'):
        frozen = {**ent, 'identite': em.get('emetteur') or ent['identite'], 'conditions': em.get('conditions') or ent['conditions'],
                  'fiscal': em.get('fiscal_cabinet') or ent['fiscal'], 'partiel': not em.get('conditions')}
        return frozen, em.get('client') or client(desk, d['matter'])
    return ent, client(desk, d['matter'])


def _line_values(d, desk=None):
    if desk is not None and _est_pack(desk, d['snapshot']):     # 5.6.121 (lot PF) : montants du profil, colonne « Taxe »
        return fpack.lignes(desk, d)
    if desk is not None and _est_ca(desk, d['snapshot']) and d['kind'] in ('facture', 'avoir'):
        return _line_values_ca(desk, d)
    out = []
    for l in d['snapshot']['lignes']:
        rate = l.get('taux_tva') or d['snapshot']['fiscal'].get('taux') or '0'
        out.append({'libelle': l['libelle'] + (' (%s)' % l['periode'] if l.get('periode') else ''), 'qte': ('%s h' % l['quantite']) if l['unite'] == 'heure' else l['quantite'],
                    'prix_ht': fees.fmt(l['prix_unitaire_ht_cents']), 'tva': ('%s %%' % rate) if d['snapshot']['fiscal']['categorie_tva'] == 'S' else d['snapshot']['fiscal']['categorie_tva'],
                    'montant_ht': fees.fmt(l['montant_ht_cents'])})
    return out


def _line_values_ca(desk, d):
    """5.6.120 (lot QC) : lignes d'une facture canadienne — montants en CAD, colonne « Taxes » (TPS, TVQ ou TVH ; non taxable)."""
    from .identites56120 import montant
    snap = d['snapshot']
    gel = (snap.get('emis') or {}).get('ca') or {}
    from . import profil56120 as P
    dev, loc = gel.get('devise') or P.devise(desk), gel.get('locale') or P.locale(desk)
    codes = ', '.join(t['code'] for t in ((snap['fiscal'].get('taxes_ca') or {}).get('taxes') or []))
    out = []
    for l in snap['lignes']:
        taxable = taxes_ca._taxable(l)
        out.append({'libelle': l['libelle'] + (' (%s)' % l['periode'] if l.get('periode') else ''), 'qte': ('%s h' % l['quantite']) if l['unite'] == 'heure' else l['quantite'],
                    'prix_ht': montant(l['prix_unitaire_ht_cents'], dev, loc), 'tva': (codes or 'aucune') if taxable else 'non taxable',
                    'montant_ht': montant(l['montant_ht_cents'], dev, loc)})
    return out


ENTETE_LIGNES_FR = '| Prestation | Quantité | Prix HT | TVA | Montant HT |'
ENTETE_LIGNES_CA = '| Services | Quantité | Prix unitaire | Taxes | Montant |'


def preview(desk, actor, role, doc_id):
    """Aperçu NON FISCAL (aucun numéro attribué) : texte rendu, variables manquantes et contrôles."""
    d = get(desk, doc_id)
    ent, cli = render_inputs(desk, d)                          # 5.6.56 (N17)
    template = models.get(desk, d['template_id'])
    text, missing = models.render_text(template, _values(desk, d, ent, cli, number=d['number'] or '', issue_date=d['issue_date']), _line_values(d, desk))
    if _est_pack(desk, d['snapshot']):                          # 5.6.121 (lot PF) : en-tête des lignes sans « HT » ni « TVA »
        text = text.replace(ENTETE_LIGNES_FR, fpack.ENTETE_LIGNES)
    elif _est_ca(desk, d['snapshot']) and d['kind'] in ('facture', 'avoir'):     # 5.6.120 (lot QC) : en-tête des lignes d'une facture canadienne
        text = text.replace(ENTETE_LIGNES_FR, ENTETE_LIGNES_CA)
    return {'texte': text, 'variables_manquantes': missing, 'controles': check(desk, actor, role, doc_id, persist=False)}


REQUIRED_FOR_ISSUE = ('cabinet_identite', 'cabinet_adresse', 'cabinet_siren', 'client_identite', 'client_adresse', 'date_prestation', 'mentions_tva', 'total_ht',
                      'ventilation_tva', 'total_ttc', 'modalites_paiement', 'clause_retard_adaptee_client')
# 5.6.120 (lot QA2, § 15.2) : mentions exigées par le seul droit français (SIREN, TVA, clause de retard du code de commerce) ; une facture
# canadienne n'est jamais refusée faute de l'une d'elles.
REQUIRED_FR_SEULEMENT = ('cabinet_siren', 'mentions_tva', 'ventilation_tva', 'clause_retard_adaptee_client')
# 5.6.120 (lot QC) : mentions exigées d'une facture canadienne (modèle « Facture (Québec) ») ; le blocage « taxes canadiennes à qualifier »
# (lot QA2) est remplacé par le calcul de ``taxes_ca56120`` et ses questions précises.
REQUIRED_CA = ('cabinet_identite', 'cabinet_adresse', 'client_identite', 'client_adresse', 'lieu_fourniture', 'ventilation_taxes', 'total_ttc',
               'modalites_paiement', 'cabinet_tps', 'cabinet_tvq')


def check(desk, actor, role, doc_id, persist=True):
    """Rapport de contrôle en langage clair : bloquants (empêchent l'approbation ou l'émission) et avertissements. Aucun envoi."""
    d = get(desk, doc_id)
    report = _report(desk, d)
    if persist:
        desk.db.execute('UPDATE b53_documents SET checks_json=?,state=CASE WHEN state=\'brouillon\' THEN \'a_controler\' ELSE state END WHERE id=?',
                        (json.dumps(report, ensure_ascii=False), doc_id))
        desk.db.commit()
    return report


def _report(desk, d):
    """Contrôles déterministes d'un document (lecture seule, aucune validation de transaction : utilisable sous le verrou d'émission)."""
    ent, cli = render_inputs(desk, d)
    snap = d['snapshot']
    blockers, warnings = list(snap['fiscal']['bloquants']), []
    current_fiscal = snap['fiscal']
    fr = juridiction56120.controles_francais(desk, d['matter'])   # 5.6.120 (lot QA2) : contrôles français pour un cabinet et un dossier français seulement
    ca = _est_ca(desk, snap)                                   # 5.6.120 (lot QC) : taxes canadiennes (le régime suit le droit du cabinet)
    pk = _est_pack(desk, snap)                                 # 5.6.121 (lot PF) : régime « sans module fiscal vérifié »
    if pk:
        ca = False
    if ca and snap['fiscal'].get('regime') != 'taxes_ca':
        blockers = []                                          # questions de TVA française d'un brouillon calculé avant le passage au droit canadien
    if pk and snap['fiscal'].get('regime') != fpack.REGIME:
        blockers = []                                          # questions d'un brouillon calculé avant le passage à un autre droit
    if d['state'] in EDITABLE:
        # 5.6.56 (audit 5.6.55, N10 et N11) : qualité du client ou régime du cabinet modifiés depuis le calcul du brouillon -> recalcul
        # explicite exigé (« Enregistrer et recalculer ») ; les montants ne sont jamais réécrits à l'insu de l'avocat.
        recalc = None
        if ca or pk:                                           # 5.6.120 (lot QC) : lieu de fourniture, client, inscriptions ou taux datés modifiés
            try:
                recalc = compute(snap, ent, cli, desk=desk, matter=d['matter'])
                current_fiscal = recalc['fiscal']
            except Stop:
                current_fiscal = snap['fiscal']
        else:
            current_fiscal = fiscal.qualify(ent, cli, snap.get('choix_fiscal') or {})
        if current_fiscal != snap['fiscal']:
            try:
                after = (recalc or compute(snap, ent, cli))['totaux']
                fmt = (lambda c: _montant_ca(desk, c)) if ca else ((lambda c: fpack.montant(desk, c)) if pk else fees.fmt)
                if pk:
                    delta = ' (taxes du brouillon %s ; après recalcul %s, total %s)' % (fmt(snap['totaux']['tva_cents']), fmt(after['tva_cents']),
                                                                                       fmt(after['ttc_cents']))
                else:
                    delta = ' (%s du brouillon %s ; après recalcul %s, total TTC %s)' % ('Taxes' if ca else 'TVA', fmt(snap['totaux']['tva_cents']),
                                                                                       fmt(after['tva_cents']), fmt(after['ttc_cents']))
            except Stop:
                delta = ''
            if pk:
                blockers.append('Taxe du cabinet, taux du document ou confirmation modifiés depuis le calcul : cliquez sur « Enregistrer et recalculer » '
                                'avant d’approuver%s.' % delta)
            else:
                blockers.append(('Client, lieu de fourniture, inscriptions ou taux de taxes modifiés depuis le calcul : cliquez sur « Enregistrer et '
                                 'recalculer » avant d’approuver%s.' if ca else 'Client ou régime fiscal du cabinet modifié depuis le calcul : cliquez sur '
                                 '« Enregistrer et recalculer » avant d’approuver%s.') % delta)
            blockers.extend(b for b in current_fiscal['bloquants'] if b not in blockers)
    if not snap['lignes']:
        blockers.append('Aucune ligne : ajoutez au moins une prestation.')
    if d['kind'] in ('facture', 'avoir'):
        if not cli.get('kind'):
            blockers.append('La qualité du client manque (professionnel, particulier ou organisme public).')
        if fr and current_fiscal['perimetre'] == 'b2b_fr' and not cli.get('siren'):
            blockers.append('Le SIREN du client professionnel manque (mention obligatoire des factures entre professionnels).')
        ident = ent['identite']
        if ident.get('iban') and not iban_ok(ident['iban']) and d['state'] in EDITABLE:
            blockers.append('L’IBAN du cabinet est invalide (longueur ou clé de contrôle) : corrigez-le dans Réglages avant de l’imprimer sur une facture.')
        for label, value in (('SIREN du cabinet', ident.get('siren')), ('SIRET du cabinet', ident.get('siret')), ('SIREN du client', cli.get('siren'))):
            if value and not luhn_ok(value):
                warnings.append('%s : la clé de contrôle ne correspond pas ; vérifiez le numéro au registre.' % label)
        if ident.get('siren') and ident.get('siret') and not re.sub(r'\s+', '', ident['siret']).startswith(re.sub(r'\s+', '', ident['siren'])):
            warnings.append('Le SIRET du cabinet ne commence pas par son SIREN.')
        if fr and any(l['nature'] == 'debours' for l in snap['lignes']):
            blockers.append('Une ligne de débours doit être qualifiée (article 267 du CGI) : utilisez « frais refacturés » ou retirez-la.')
        if snap['totaux']['net_a_payer_cents'] < 0:
            blockers.append('Le net à payer est négatif : vérifiez les provisions imputées.')
        if ent['autorite'] != 'interne':
            warnings.append('La numérotation relève de %s : la facture y sera préparée, AxiorHub ne délivre pas de second numéro.' % AUTHORITIES[ent['autorite']])
        elif _plusieurs_postes(desk):   # 5.6.120 (lot PV2) : aucune numérotation locale concurrente entre postes synchronisés
            warnings.append(MESSAGE_PLUSIEURS_POSTES)
    if d['kind'] == 'facture' and d['subtype'] == 'solde' and not snap.get('reference_convention'):
        blockers.append('Une facture de solde se rattache à une convention.')
    if d['kind'] in ('convention', 'lettre_mission') and snap['totaux']['ht_cents'] == 0 and not (snap.get('estimation') or {}).get('retenu_cents') == 0:
        blockers.append('Le prix convenu est absent : retenez une estimation ou saisissez le forfait.')
    if d['kind'] in ('convention', 'lettre_mission', 'devis') and snap['fiscal']['perimetre'] == 'b2c':
        warnings.append('Client consommateur : joignez l’annexe d’information (médiation, rétractation si le contrat est conclu à distance ou hors établissement).')
    template = models.get(desk, d['template_id'])
    _, missing = models.render_text(template, _values(desk, d, ent, cli, number=d['number'] or 'NUMERO', issue_date=d['issue_date'] or _today(desk).isoformat()),
                                    _line_values(d, desk))
    required = REQUIRED_CA if ca and d['kind'] in ('facture', 'avoir') else REQUIRED_FOR_ISSUE   # 5.6.120 (lot QC)
    if pk:
        required = fpack.REQUIS                                # 5.6.121 (lot PF) : aucune mention propre au droit français ou québécois exigée
    hard = [x for x in missing if (x in required and (fr or x not in REQUIRED_FR_SEULEMENT)) or (d['kind'] not in ('facture', 'avoir') and not pk)]
    if hard:
        blockers.append('Informations à compléter : %s.' % ', '.join(x.replace('_', ' ') for x in hard[:12]))
    soft = [x for x in missing if x not in hard]
    if soft:
        warnings.append('Mentions facultatives non renseignées : %s.' % ', '.join(x.replace('_', ' ') for x in soft[:12]))
    if d['kind'] == 'facture' and snap.get('reference_convention') and d['subtype'] == 'temps':
        conv = get(desk, snap['reference_convention']['id']) if snap['reference_convention'].get('id') else None
        if conv and conv['subtype'] == 'forfait':
            warnings.append('La convention prévoit un forfait : ces temps ne doivent pas être facturés en plus des diligences incluses au forfait.')
    for p in d.get('payments') or []:                          # 5.6.56 (N25) : dates impossibles enregistrées avant la 5.6.56
        try:
            day_value(p['day'])
        except Stop:
            warnings.append('Règlement du %s : date impossible enregistrée avant la 5.6.56, à corriger (la valeur saisie est conservée).' % p['day'])
    if d['kind'] == 'avoir' and d.get('origin'):                 # 5.6.56 (N18) : cumul des avoirs émis sur la facture d'origine
        try:
            src = json.loads(desk.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?', (d['origin'],)).fetchone()['snapshot_json'])['totaux']
            done_ht, done_ttc = _credited(desk, d['origin'], exclude=d['id'])
            if snap['totaux']['ttc_cents'] > src['ttc_cents'] - done_ttc or snap['totaux']['ht_cents'] > src['ht_cents'] - done_ht:
                blockers.append('Facture d’origine : %s TTC ; déjà rectifié : %s ; encore rectifiable : %s. Réduisez l’avoir.' % (
                    fees.fmt(src['ttc_cents']), fees.fmt(done_ttc), fees.fmt(max(0, src['ttc_cents'] - done_ttc))))
        except (TypeError, KeyError):
            blockers.append('Facture d’origine de l’avoir introuvable.')
    if pk:                                                     # 5.6.121 (lot PF) : taxe annoncée non relue, mentions du pays à vérifier
        warnings.extend(w for w in current_fiscal.get('avertissements') or [] if w not in warnings)
    if ca and d['kind'] in ('facture', 'avoir'):              # 5.6.120 (lot QC) : taxes canadiennes calculées ; mentions selon le total
        warnings.extend(w for w in current_fiscal.get('avertissements') or [] if w not in warnings)
        tc = current_fiscal.get('taxes_ca') or {}
        ex = taxes_ca.exigences(snap['totaux']['ttc_cents'], bool(tc.get('taxes')))
        if ex['acheteur'] and not str(cli.get('nom') or '').strip():
            blockers.append('Facture de 500 $ ou plus (taxes comprises) : le nom de l’acheteur est obligatoire (Revenu Québec).')
        if ex['acheteur'] and not str(ent['conditions'].get('modalites') or '').strip():
            blockers.append('Facture de 500 $ ou plus (taxes comprises) : les modalités de paiement sont obligatoires (Revenu Québec) ; indiquez-les '
                            'dans la fiche du cabinet.')
        if ex['numeros'] and not tc.get('inscriptions') and tc.get('taxes'):
            blockers.append(taxes_ca.QUESTIONS['inscription_tps'])
    report = {'bloquants': blockers, 'avertissements': warnings, 'variables_manquantes': missing, 'controle_le': _now(),
              'conforme': not blockers, 'portee': 'Contrôles AxiorHub (mentions, fiscalité, calculs) ; validation XSD/Schematron et plateforme non incluses.'}
    return report


def approval_hash(desk, d):
    ent = entity(desk)
    return _sha({'snapshot': d['snapshot'], 'template': d['template_id'], 'kind': d['kind'], 'matter': d['matter'], 'entity_version': ent['version'],
                 'client': client(desk, d['matter']), 'route': ent['transport'] if d['kind'] in ('facture', 'avoir') else 'remise'})


def approve(desk, actor, role, doc_id, version, shown_hash=''):
    """Approbation d'une VERSION précise (empreinte du contenu, du client, du cabinet et du trajet) par un compte habilité."""
    _require(desk, actor, role, 'facturation')
    d = get(desk, doc_id)
    if d['state'] not in ('brouillon', 'a_controler', 'approuve'):
        raise Stop('document_emis_non_modifiable')
    if int(version) != d['version']:
        raise Stop('version_en_conflit')
    report = check(desk, actor, role, doc_id)
    if report['bloquants']:
        raise Stop('document_a_completer')
    h = approval_hash(desk, get(desk, doc_id))
    if shown_hash and shown_hash != h:
        raise Stop('fiche_modifiee_depuis_affichage')
    now = _now()
    series, number = d['series'], d['number']
    if d['kind'] in ('devis', 'convention', 'lettre_mission') and not d['number']:
        series, number = _next_number(desk, d['kind'])          # référence commerciale (non fiscale) attribuée à l'approbation
    cur = desk.db.execute("UPDATE b53_documents SET state='approuve',approved_hash=?,approved_by=?,approved_at=?,number=?,series=?,version=version+1,updated=? "
                          "WHERE id=? AND version=?", (h, actor, now, number, series or '', now, doc_id, d['version']))
    if not cur.rowcount:
        desk.db.rollback()
        raise Stop('version_en_conflit')
    _event(desk, doc_id, 'approbation', {'empreinte': h[:16]}, actor)
    desk.db.commit()
    return get(desk, doc_id)


MESSAGE_PLUSIEURS_POSTES = ('Plusieurs postes synchronisés : AxiorHub ne délivre pas de numéro de facture (deux postes produiraient le même). Choisissez '
                            'l’outil de facturation en ligne comme autorité de numérotation ; la facture y sera émise.')


def _plusieurs_postes(desk):
    """5.6.120 (lot PV2) : ce poste partage un espace avec d'autres postes (numérotation unique, chronologique et continue exigée)."""
    try:
        from .sync56120_postes import plusieurs_postes
        return plusieurs_postes(desk)
    except Exception:   # noqa: BLE001 — synchronisation absente : poste seul
        return False


def _next_number(desk, kind, year=None):
    """Numéro suivant de la série (préfixe + année) sous verrou de la transaction appelante ; jamais réutilisé."""
    year = year or _today(desk).year
    series = '%s-%d' % (SERIES[kind], year)
    row = desk.db.execute('SELECT last_number,version FROM b53_sequences WHERE entity=? AND series=?', ('cabinet', series)).fetchone()
    if row:
        n = row['last_number'] + 1
        cur = desk.db.execute('UPDATE b53_sequences SET last_number=?,last_date=?,version=version+1 WHERE entity=? AND series=? AND version=?',
                              (n, _today(desk).isoformat(), 'cabinet', series, row['version']))
        if not cur.rowcount:
            raise Stop('numerotation_concurrente')
    else:
        n = 1
        desk.db.execute('INSERT INTO b53_sequences(entity,series,last_number,last_date) VALUES(?,?,?,?)', ('cabinet', series, n, _today(desk).isoformat()))
    return series, '%s-%04d' % (series, n)


# ------------------------------------------------------------------------------------------------ émission
def issue(desk, actor, role, doc_id, idem_key):
    """Émission d'une facture ou d'un avoir APPROUVÉ : numéro définitif et date attribués atomiquement (une seule fois par clé),
    instantané figé, fichiers produits depuis cet instantané puis publiés dans FACTURATION. Une panne de publication laisse la
    facture émise avec « fichiers à publier » : le numéro n'est jamais réattribué."""
    _require(desk, actor, role, 'facturation')
    key = str(idem_key or '')
    if not re.fullmatch(r'[A-Za-z0-9-]{8,80}', key):
        raise Stop('identifiant_requete_invalide')
    d = get(desk, doc_id)
    if d['kind'] not in ('facture', 'avoir'):
        raise Stop('emission_reservee_aux_factures')
    if d['issue_key'] == key or d['number']:
        if d['files_state'] == 'a_publier':
            publish(desk, doc_id)
        return get(desk, doc_id)                                # même clic ou déjà émise : aucune seconde émission
    ent = entity(desk)
    if ent['autorite'] != 'interne':
        raise Stop('numerotation_par_outil_de_reference')
    if _plusieurs_postes(desk):   # 5.6.120 (lot PV2) : plusieurs postes : la numérotation relève de l'outil de facturation en ligne
        raise Stop('numerotation_unique_plusieurs_postes')
    if d['state'] != 'approuve' or approval_hash(desk, d) != d['approved_hash']:
        raise Stop('approbation_requise_ou_perimee')
    if check(desk, actor, role, doc_id, persist=False)['bloquants']:
        raise Stop('document_a_completer')
    if desk.db.in_transaction:
        desk.db.commit()
    # 5.6.56 (audit 5.6.55, N16, N18, N27) : sous le verrou, la ligne est RELUE en entier ; état, version et empreinte approuvée
    # doivent être ceux validés ; les contrôles sont refaits sans validation implicite ; l'UPDATE exige la version et l'état attendus.
    # Numéro, instantané, réservations, version et événement forment un seul bloc : une panne avant le COMMIT annule tout.
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        d = get(desk, doc_id)
        if d['number']:
            desk.db.rollback()
            return get(desk, doc_id)
        if d['state'] != 'approuve' or not d['approved_hash'] or approval_hash(desk, d) != d['approved_hash']:
            raise Stop('facture_modifiee_depuis_validation')
        if _report(desk, d)['bloquants']:
            raise Stop('document_a_completer')
        ent = entity(desk)
        if ent['autorite'] != 'interne':
            raise Stop('numerotation_par_outil_de_reference')
        if _plusieurs_postes(desk):   # 5.6.120 (lot PV2) : relu sous le verrou d'émission
            raise Stop('numerotation_unique_plusieurs_postes')
        series, number = _next_number(desk, d['kind'])
        today = _today(desk).isoformat()
        snap = d['snapshot']
        if not snap['dates'].get('echeance'):
            snap['dates']['echeance'] = (date.fromisoformat(today) + timedelta(days=int(ent['conditions'].get('delai_paiement_jours') or 30))).isoformat()
        snap['emis'] = {'numero': number, 'date': today, 'emetteur': ent['identite'], 'client': client(desk, d['matter']), 'fiscal': snap['fiscal'],
                        'conditions': ent['conditions'], 'fiscal_cabinet': ent['fiscal'], 'modele': d['template_id'], 'entite_version': ent['version']}
        if _est_pack(desk, snap):                              # 5.6.121 (lot PF) : devise et format du profil figés
            snap['emis']['pack'] = fpack.gel(desk)
        elif _est_ca(desk, snap):                              # 5.6.120 (lot QC) : devise, format, banque, identifiants et avances figés
            snap['emis']['ca'] = _gel_ca(desk, d)
        cur = desk.db.execute("UPDATE b53_documents SET state='emise',number=?,series=?,issue_date=?,issue_key=?,snapshot_json=?,files_state='a_publier',"
                              "payment_state='impayee',version=version+1,updated=? WHERE id=? AND version=? AND state='approuve' AND number IS NULL "
                              "AND approved_hash=?", (number, series, today, key, json.dumps(snap, ensure_ascii=False), _now(), doc_id, d['version'],
                                                      d['approved_hash']))
        if cur.rowcount != 1:
            raise Stop('facture_modifiee_depuis_validation')
        desk.db.execute("UPDATE b53_allocations SET state='facture' WHERE document=?", (doc_id,))
        desk.db.execute('INSERT INTO b53_versions(document,version,snapshot_json,author,action,at) VALUES(?,?,?,?,?,?)',
                        (doc_id, d['version'] + 1, json.dumps(snap, ensure_ascii=False), actor, 'emission', _now()))
        _event(desk, doc_id, 'emission', {'numero': number}, actor)
        if d['kind'] == 'avoir' and d['origin']:
            desk.db.execute("UPDATE b53_documents SET state='rectifiee',updated=? WHERE id=?", (_now(), d['origin']))
            _event(desk, d['origin'], 'rectification', {'avoir': number}, actor)
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    try:                                                        # relevé commun des factures (Cabinet › Temps et honoraires)
        from . import time500
        sign = -1 if d['kind'] == 'avoir' else 1
        time500.add_invoice(desk, d['matter'], number, today, str(fees.euros(sign * d['snapshot']['totaux']['ttc_cents'])),
                            note=KINDS[d['kind']], origin='facturation5653', external_id=doc_id)
    except Exception:   # noqa: BLE001 — relevé indicatif ; le registre 5.6.53 fait foi
        pass
    publish(desk, doc_id)
    return get(desk, doc_id)


def snapshot_for_xml(desk, d):
    snap = d['snapshot']
    em = snap.get('emis') or {}
    ident, cli = em.get('emetteur') or entity(desk)['identite'], em.get('client') or client(desk, d['matter'])
    origin = None
    if d['origin']:
        o = get(desk, d['origin'])
        origin = {'numero': o['number'], 'date': o['issue_date']}
    return {'numero': d['number'] or '', 'date_emission': d['issue_date'] or _today(desk).isoformat(), 'date_echeance': snap['dates'].get('echeance'),
            'date_prestation': snap['dates'].get('prestation') or d['issue_date'], 'type_fiscal': 'avoir' if d['kind'] == 'avoir' else (
                'facture_acompte' if d['subtype'] == 'provision' else 'facture'), 'lignes': snap['lignes'], 'totaux': snap['totaux'], 'fiscal': snap['fiscal'],
            'profil_secret': snap.get('profil_secret', True), 'reference_convention': (snap.get('reference_convention') or {}).get('numero'),
            'facture_origine': origin, 'clause_retard': fiscal.late_payment_clause(snap['fiscal']['perimetre']),
            'emetteur': {'nom': ident.get('nom'), 'siren': (ident.get('siren') or '').replace(' ', ''), 'tva': ident.get('tva'), 'email': ident.get('email'),
                         'iban': ident.get('iban'), 'adresse': {'ligne1': ident.get('adresse_ligne1'), 'code_postal': ident.get('code_postal'),
                                                               'ville': ident.get('ville'), 'pays': ident.get('pays') or 'FR'}},
            'client': {'nom': cli.get('nom'), 'siren': (cli.get('siren') or '').replace(' ', ''), 'tva': cli.get('vat_number'), 'email': cli.get('email'),
                       'adresse': {'ligne1': cli.get('adresse_ligne1'), 'code_postal': cli.get('code_postal'), 'ville': cli.get('ville'), 'pays': cli.get('country') or 'FR'}},
            'termes_confidentiels': snap.get('termes_confidentiels') or []}


def billing_folder(desk, m):
    """Sous-dossier FACTURATION du dossier client (nom réglable comme les autres sous-dossiers du cabinet)."""
    from .docrequest520 import folders
    name = folders(desk).get('facturation') or FOLDER
    return clean_path(m['path'] + '/' + name)


def _safe_name(text):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', str(text or '')).strip()[:80]


def build_files(desk, d):
    """Fichiers depuis l'instantané (facture et avoir : Word, PDF/A-3 avec XML CII si LibreOffice est présent, XML CII et UBL)."""
    from . import facturx5653 as fx
    ent, cli = render_inputs(desk, d)                          # 5.6.56 (N17) : Word, PDF et XML depuis le même paquet émis
    template = models.get(desk, d['template_id'])
    values = _values(desk, d, ent, cli, number=d['number'] or '', issue_date=d['issue_date'])
    docx, missing = models.render_docx(template, values, _line_values(d, desk), models.logo(desk), draft=not d['number'] and d['kind'] in ('facture', 'avoir'))
    files = {'docx': docx}
    report = {}
    if d['kind'] in ('facture', 'avoir') and d['number'] and (_est_ca(desk, d['snapshot']) or _est_pack(desk, d['snapshot'])):
        # 5.6.120 (lot QC) : aucune facturation électronique obligatoire pour un cabinet d'avocats au Québec ; Factur-X réservé à la France
        # 5.6.121 (lot PF) : aucun module de facture électronique vérifié pour les autres droits
        report = {'facturx': fpack.FACTURX if _est_pack(desk, d['snapshot']) else
                  'Sans objet : facture canadienne (aucune facturation électronique obligatoire) ; Word et PDF seulement.'}
        try:
            files['pdf'] = fx.office_pdf(docx)
        except Stop as ex:
            files['pdf'], report['pdf'] = None, str(ex).split(':')[0]
    elif d['kind'] in ('facture', 'avoir') and d['number']:
        xsnap = snapshot_for_xml(desk, d)
        xml = fx.cii(xsnap)
        files['cii'] = xml.encode('utf-8')
        files['ubl'] = fx.ubl(xsnap).encode('utf-8')
        visible, _ = models.render_text(template, values, _line_values(d, desk))
        report = fx.check_cii(xml, xsnap, visible)
        try:
            pdf = fx.office_pdf(docx)
        except Stop as ex:
            pdf, report['pdf'] = None, str(ex).split(':')[0]
        if pdf:
            try:
                files['pdf'] = fx.embed_xml(pdf, files['cii'])
                report['facturx'] = 'PDF/A-3 avec factur-x.xml (relation Alternative) — validation PDF/A non exécutée ici'
                if fx.embedded_xml(files['pdf']) != files['cii']:
                    raise Stop('xml_joint_illisible')
            except Stop as ex:
                files['pdf'] = pdf
                report['facturx'] = 'PDF produit sans XML joint : %s' % str(ex).split(':')[0]
        else:
            report.setdefault('facturx', 'LibreOffice absent : PDF/A-3 et Factur-X non produits (XML CII et UBL disponibles)')
    else:
        try:
            files['pdf'] = fx.office_pdf(docx)
        except Stop:
            files['pdf'] = None
    return files, report, missing


FILE_KINDS = (('docx', '.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'), ('pdf', '.pdf', 'application/pdf'),
              ('cii', ' - factur-x.xml', 'application/xml'), ('ubl', ' - UBL.xml', 'application/xml'))


def issued_files(desk, d, client_dav=None):
    """5.6.56 (N17, N24) : octets ORIGINAUX d'une facture ou d'un avoir émis, conservés dans AxiorHub à la première production ;
    toute republication sert ces octets (aucune reconstruction silencieuse depuis le profil courant). Document émis avant la 5.6.56 :
    les fichiers déjà publiés dont l'empreinte correspond à celle enregistrée sont repris comme originaux (jamais une reconstruction)."""
    ensure_schema(desk)
    if not (d['number'] and d['kind'] in ('facture', 'avoir')):
        files, report, _ = build_files(desk, d)
        return files, report
    rows = {r['key']: bytes(r['data']) for r in desk.db.execute('SELECT key,data FROM b56_issued_files WHERE document=?', (d['id'],))}
    if not rows and d['files'] and client_dav is not None:
        for key, entry in d['files'].items():
            try:
                st = client_dav.stat(entry['chemin'])
                data = client_dav.download({'path': entry['chemin'], 'etag': st['etag'], 'size': st.get('size', 0)})
            except (Stop, KeyError, TypeError):
                continue
            if hashlib.sha256(data).hexdigest() == entry.get('sha256'):
                desk.db.execute('INSERT OR IGNORE INTO b56_issued_files(document,key,sha256,size,data,created) VALUES(?,?,?,?,?,?)',
                                (d['id'], key, entry['sha256'], len(data), data, _now()))
                rows[key] = data
        desk.db.commit()
    if rows or d['files']:
        return rows, dict((d['checks'] or {}).get('structure') or {})
    files, report, _ = build_files(desk, d)
    for key, data in files.items():
        if data:
            desk.db.execute('INSERT OR IGNORE INTO b56_issued_files(document,key,sha256,size,data,created) VALUES(?,?,?,?,?,?)',
                            (d['id'], key, hashlib.sha256(data).hexdigest(), len(data), data, _now()))
    desk.db.commit()
    return files, report


def _remote_sha(client_dav, path):
    st = client_dav.stat(path)
    return hashlib.sha256(client_dav.download({'path': path, 'etag': st['etag'], 'size': st.get('size', 0)})).hexdigest()


def publish(desk, doc_id):
    """Publication dans FACTURATION : écriture exclusive, RELECTURE et empreinte de chaque fichier, y compris des fichiers déjà
    publiés (5.6.56, N24). Un fichier modifié dans le stockage n'est jamais écrasé : état « conflit », original conservé dans AxiorHub
    et restaurable en copie. Reprise idempotente."""
    d = get(desk, doc_id)
    m = _matter(desk, d['matter'])
    from .document_projects import _dav
    client_dav = _dav(desk)
    folder = billing_folder(desk, m)
    try:
        client_dav.ensure_folder(folder, clean_path(m['path']))
    except Stop:
        pass
    files, report = issued_files(desk, d, client_dav)
    who = _safe_name(((d['snapshot'].get('emis') or {}).get('client') or client(desk, d['matter'])).get('nom') or 'client')
    stem = '%s - %s - %s' % (d['number'] or ('brouillon ' + d['id'][-6:]), KINDS[d['kind']], who)
    published = dict(d['files'])
    ok, conflict = True, False
    now = _now()
    for key, ext, ctype in FILE_KINDS:
        data = files.get(key)
        if key in published:                                   # déjà publié : relu et comparé à l'empreinte ENREGISTRÉE
            path, recorded = published[key]['chemin'], published[key].get('sha256')
            try:
                remote = _remote_sha(client_dav, path)
            except Stop:
                remote = None
            if remote is not None and remote == recorded:
                published[key]['verifie_le'] = now
                published[key].pop('etat', None)
                continue
            if remote is None:                                 # fichier absent : l'original conservé est redéposé (rien n'est écrasé)
                if data and hashlib.sha256(data).hexdigest() == recorded:
                    try:
                        client_dav.put_file(path, data, ctype)
                        if _remote_sha(client_dav, path) == recorded:
                            published[key].update(verifie_le=now, restaure_le=now)
                            published[key].pop('etat', None)
                            continue
                    except Stop:
                        pass
                ok = False
                published[key]['etat'] = 'absent_du_stockage'
                continue
            ok, conflict = False, True
            published[key]['etat'] = 'modifie_dans_le_stockage'
            report.setdefault('conflits', []).append(path)
            continue
        if not data:
            continue
        sha = hashlib.sha256(data).hexdigest()
        path = folder + '/' + stem + ext
        try:
            client_dav.put_file(path, data, ctype)
        except Stop:
            pass
        try:
            remote = _remote_sha(client_dav, path)            # 5.6.56 : relecture systématique avant de déclarer « publié »
        except Stop:
            ok = False
            continue
        if remote != sha:
            ok, conflict = False, True
            report.setdefault('conflits', []).append(path)
            continue
        published[key] = {'chemin': path, 'sha256': sha, 'verifie_le': now}
    state = 'publies' if ok else ('conflit' if conflict else 'a_publier')
    desk.db.execute('UPDATE b53_documents SET files_json=?,files_state=?,checks_json=?,updated=? WHERE id=?',
                    (json.dumps(published, ensure_ascii=False), state, json.dumps({**d['checks'], 'structure': report}, ensure_ascii=False, default=str), _now(), doc_id))
    _event(desk, doc_id, 'publication', {'fichiers': [v['chemin'] for v in published.values()], 'etat': state})
    desk.db.commit()
    return get(desk, doc_id)


def restore_copy(desk, actor, role, doc_id):
    """5.6.56 (N24) : fichier émis modifié dans le stockage -> l'ORIGINAL conservé est déposé en copie à côté (« original émis »),
    le fichier modifié n'est ni écrasé ni supprimé ; le registre pointe ensuite sur la copie vérifiée."""
    _require(desk, actor, role, 'facturation')
    d = get(desk, doc_id)
    if d['files_state'] != 'conflit':
        return d
    from .document_projects import _dav
    client_dav = _dav(desk)
    files, _ = issued_files(desk, d)
    published = dict(d['files'])
    now = _now()
    for key, ext, ctype in FILE_KINDS:
        entry = published.get(key) or {}
        if entry.get('etat') != 'modifie_dans_le_stockage' or not files.get(key):
            continue
        base = entry['chemin'][:-len(ext)] if entry['chemin'].endswith(ext) else entry['chemin']
        path = base + ' (original émis)' + ext
        client_dav.put_file(path, files[key], ctype)
        sha = hashlib.sha256(files[key]).hexdigest()
        if _remote_sha(client_dav, path) != sha:
            raise Stop('publication_non_verifiee')
        published[key] = {'chemin': path, 'sha256': sha, 'verifie_le': now, 'remplace': entry['chemin']}
    state = 'publies' if not any((v or {}).get('etat') for v in published.values()) else 'conflit'
    desk.db.execute('UPDATE b53_documents SET files_json=?,files_state=?,updated=? WHERE id=?', (json.dumps(published, ensure_ascii=False), state, now, doc_id))
    _event(desk, doc_id, 'restauration_original', {'fichiers': [v['chemin'] for v in published.values()]}, actor)
    desk.db.commit()
    return get(desk, doc_id)


def preview_file(desk, actor, role, doc_id):
    """5.6.57 (§ 7.5) : aperçu PDF RÉEL — le même Word que celui qui sera produit (mention « BROUILLON » avant émission), converti par
    LibreOffice ; un document émis rend ses fichiers originaux. Sans LibreOffice : le Word est rendu, avec cette limite indiquée."""
    d = get(desk, doc_id)
    issued = bool(d['number'] and d['kind'] in ('facture', 'avoir'))
    stem = _safe_name('%s %s' % (KINDS.get(d['kind'], 'Document'), d['number'] or 'brouillon')) or 'apercu'
    if issued:
        files, _ = issued_files(desk, d)
        if files.get('pdf'):
            return {'name': stem + '.pdf', 'mime': 'application/pdf', 'data': files['pdf'], 'limite': ''}
        docx = files.get('docx')
    else:
        ent, cli = render_inputs(desk, d)
        template = models.get(desk, d['template_id'])
        docx, _ = models.render_docx(template, _values(desk, d, ent, cli, number=d['number'] or '', issue_date=d['issue_date']), _line_values(d, desk),
                                     models.logo(desk), draft=True)
    from . import facturx5653 as fx
    try:
        pdf = fx.office_pdf(docx) if docx else None
    except Stop:
        pdf = None
    if pdf:
        return {'name': stem + '.pdf', 'mime': 'application/pdf', 'data': pdf, 'limite': ''}
    return {'name': stem + '.docx', 'mime': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'data': docx or b'',
            'limite': 'LibreOffice absent : aperçu fourni au format Word (mise en page identique au document produit).'}


def export_draft(desk, actor, role, doc_id):
    """Brouillon ou document non fiscal (devis, convention, lettre) déposé dans FACTURATION en Word (et PDF si possible)."""
    _require(desk, actor, role, 'facturation')
    d = get(desk, doc_id)
    if d['kind'] in ('facture', 'avoir') and not d['number']:
        raise Stop('apercu_seulement_avant_emission')
    if d['kind'] in ('devis', 'convention', 'lettre_mission') and d['state'] not in ('approuve', 'envoye', 'en_signature', 'signe', 'accepte'):
        raise Stop('approbation_requise_ou_perimee')
    if d['kind'] in ('devis', 'convention', 'lettre_mission') and approval_hash(desk, d) != d['approved_hash']:
        raise Stop('approbation_requise_ou_perimee')
    return publish(desk, doc_id)


# ------------------------------------------------------------------------------------------------ après émission
def credit_note(desk, actor, role, doc_id, reason, lines=None):
    """Avoir lié à une facture émise (l'original n'est jamais modifié) ; brouillon à relire, approuver puis émettre."""
    _require(desk, actor, role, 'facturation')
    src = get(desk, doc_id)
    if src['kind'] != 'facture' or not src['number']:
        raise Stop('avoir_sur_facture_emise_seulement')
    if not str(reason or '').strip():
        raise Stop('motif_avoir_requis')
    snap = json.loads(json.dumps(src['snapshot']))
    snap.pop('emis', None)
    snap['kind'] = 'avoir'
    snap['imputations'] = []
    snap['lignes'] = lines if lines else [{k: v for k, v in l.items()} for l in snap['lignes']]
    snap['textes']['motif_avoir'] = str(reason)[:500]
    snap['textes']['facture_origine'] = '%s du %s' % (src['number'], src['issue_date'])
    em = src['snapshot'].get('emis') or {}
    hist = {**entity(desk), 'fiscal': em.get('fiscal_cabinet') or entity(desk)['fiscal']}
    tc_src = (src['snapshot'].get('fiscal') or {}).get('taxes_ca')
    pk_src = (src['snapshot'].get('fiscal') or {}).get('taxe_pack')
    if tc_src:                                                 # 5.6.120 (lot QC) : avoir d'une facture canadienne : lieu, inscriptions et date de la facture
        snap['taxes_ca_fige'] = {'contexte': tc_src.get('contexte') or {}, 'inscriptions': tc_src.get('inscriptions') or {}, 'jour': src['issue_date']}
    elif pk_src is not None:                                   # 5.6.121 (lot PF) : avoir d'une facture « sans module » : sa taxe, figée
        snap['pack_fige'] = fpack.taxe_figee(src['snapshot']['fiscal'])
        snap['choix_fiscal'] = {}
    elif _regime_ca(desk) or _regime_pack(desk):
        snap['fiscal_fige'] = 'fr'                             # facture française émise avant le passage du cabinet à un autre droit
    snap = compute(snap, hist, em.get('client') or client(desk, src['matter']), desk=desk, matter=src['matter'])   # 5.6.56 : régime et client HISTORIQUES
    done_ht, done_ttc = _credited(desk, src['id'])
    if snap['totaux']['ttc_cents'] > src['snapshot']['totaux']['ttc_cents']:
        raise Stop('avoir_superieur_a_la_facture')
    if snap['totaux']['ttc_cents'] > src['snapshot']['totaux']['ttc_cents'] - done_ttc or snap['totaux']['ht_cents'] > src['snapshot']['totaux']['ht_cents'] - done_ht:
        raise Stop('avoir_superieur_au_restant')                 # 5.6.56 (N18) : cumul des avoirs émis
    template = (taxes_modele(desk, 'avoir') if tc_src else (fpack.modele(desk, 'avoir') if pk_src is not None else None)) or models.default_for(desk, 'avoir')
    did = 'fin-' + secrets.token_hex(9)                       # 5.6.54 : identifiant technique unique
    now = _now()
    desk.db.execute('INSERT INTO b53_documents(id,kind,subtype,matter,state,snapshot_json,template_id,origin,engagement,created_by,created,updated) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (did, 'avoir', '', src['matter'], 'brouillon', json.dumps(snap, ensure_ascii=False), template['id'], doc_id,
                                                       src['engagement'], actor, now, now))
    _event(desk, did, 'preparation', {'avoir_de': src['number'], 'motif': str(reason)[:200]}, actor)
    desk.db.commit()
    return get(desk, did)


def record_payment(desk, actor, role, doc_id, amount, day, method, reference='', request_key=''):
    """Règlement constaté (montant, date, moyen) ; l'état « réglée » vient des règlements enregistrés, jamais d'un simple marquage.

    5.6.56 (audit 5.6.55, N21) : même référence et même contenu = résultat antérieur rendu, sans nouvel événement ; même référence
    avec un autre montant, une autre date ou un autre moyen = conflit explicite (aucun faux succès). Sans référence, deux règlements
    identiques restent deux règlements (5.6.54) ; seule la même clé de requête (double clic, nouvel envoi HTTP) les confond."""
    _require(desk, actor, role, 'facturation')
    d = get(desk, doc_id)
    if d['kind'] != 'facture' or not d['number']:
        raise Stop('reglement_sur_facture_emise_seulement')
    value = fees.cents(fees.dec(amount, 'montant'))
    if value <= 0:
        raise Stop('montant_invalide')
    day = day_value(day)                                       # 5.6.56 (N25) : date du calendrier réelle
    meth = str(method or 'virement')[:40]
    ref = re.sub(r'\s+', ' ', str(reference or '')).strip()[:120]
    rkey = str(request_key or '')
    if rkey and not re.fullmatch(r'[A-Za-z0-9-]{8,80}', rkey):
        raise Stop('identifiant_requete_invalide')
    if ref:
        pid = 'pay-' + hashlib.sha256((doc_id + '|' + ref.upper()).encode()).hexdigest()[:16]
    elif rkey:
        pid = 'pay-' + hashlib.sha256((doc_id + '|requete|' + actor + '|' + rkey).encode()).hexdigest()[:16]
    else:
        pid = 'pay-' + secrets.token_hex(8)
    old = desk.db.execute('SELECT * FROM b53_payments WHERE id=?', (pid,)).fetchone()
    if not old and ref:                                        # anciens identifiants (référence non normalisée, 5.6.54)
        old = desk.db.execute('SELECT * FROM b53_payments WHERE document=? AND upper(trim(reference))=?', (doc_id, ref.upper())).fetchone()
    if old:
        if (int(old['amount_cents']), old['day'], old['method']) == (value, day, meth):
            return get(desk, doc_id)                           # répétition identique : rien de plus n'est écrit
        raise Stop('reference_reglement_deja_utilisee')
    desk.db.execute('INSERT INTO b53_payments(id,document,amount_cents,day,method,source,reference,actor,created) VALUES(?,?,?,?,?,?,?,?,?)',
                    (pid, doc_id, value, day, meth, 'saisie', ref, actor, _now()))
    _refresh_payment_state(desk, doc_id)
    _event(desk, doc_id, 'reglement', {'montant': value, 'date': day, 'reglement': pid}, actor)
    desk.db.commit()
    try:                                                       # 5.6.88 : projet d'accusé de paiement, à relire ; rien n'est envoyé
        from . import accuses5688
        accuses5688.propose(desk, doc_id, pid)
    except Exception as ex:   # noqa: BLE001 — le règlement est enregistré : l'accusé n'est qu'une proposition
        desk.db.rollback()
        desk.audit('accuses5688_echec', {'document': doc_id, 'raison': str(ex)[:120]})
    return get(desk, doc_id)


def invoice_balance(desk, doc_id):
    """5.6.88 : reste dû d'une facture émise, en centimes (net à payer moins règlements vérifiés), relu à chaque appel."""
    d = desk.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?', (str(doc_id),)).fetchone()
    if not d:
        raise Stop('document_financier_absent')
    paid = desk.db.execute('SELECT COALESCE(SUM(amount_cents),0) FROM b53_payments WHERE document=? AND verified=1', (str(doc_id),)).fetchone()[0]
    return int(json.loads(d['snapshot_json'])['totaux']['net_a_payer_cents']) - int(paid)


def _refresh_payment_state(desk, doc_id):
    d = desk.db.execute('SELECT snapshot_json FROM b53_documents WHERE id=?', (doc_id,)).fetchone()
    due = json.loads(d['snapshot_json'])['totaux']['net_a_payer_cents']
    paid = desk.db.execute('SELECT COALESCE(SUM(amount_cents),0) FROM b53_payments WHERE document=? AND verified=1', (doc_id,)).fetchone()[0]
    state = 'reglee' if paid >= due else ('partielle' if paid > 0 else 'impayee')
    desk.db.execute('UPDATE b53_documents SET payment_state=?,updated=? WHERE id=?', (state, _now(), doc_id))


def submit(desk, actor, role, doc_id):
    """Transmission par le SEUL trajet configuré (une opération par facture) ; l'envoi est validé sur la fiche d'opération."""
    _require(desk, actor, role, 'facturation')
    d = get(desk, doc_id)
    if d['kind'] not in ('facture', 'avoir') or not d['number']:
        raise Stop('transmission_apres_emission')
    if d['delivery_op']:
        return {'operation': d['delivery_op'], 'deja': True}
    ent = entity(desk)
    route = ent['transport']
    if route == 'aucun':
        raise Stop('aucun_trajet_configure')
    if route not in QUALIFIED_TRANSPORTS:
        raise Stop('trajet_non_qualifie')
    pdf = (d['files'] or {}).get('pdf')
    if not pdf or 'Alternative' not in str(d['checks'].get('structure', {}).get('facturx', '')) and 'factur-x' not in str(d['checks'].get('structure', {}).get('facturx', '')):
        raise Stop('facturx_requis_pour_la_transmission')
    if not d['checks'].get('structure', {}).get('ok'):
        raise Stop('controles_structure_en_echec')
    from . import connexions5652 as cx
    t = d['snapshot']['totaux']
    op = cx.prepare(desk, actor, role, 'facturation.transmettre', {
        'matter': d['matter'], 'document': pdf['chemin'], 'title': '%s %s' % (KINDS[d['kind']], d['number']), 'content_type': 'application/pdf',
        'numero': d['number'], 'date_echeance': d['snapshot']['dates'].get('echeance'), 'total_ht': fees.fmt(t['ht_cents']), 'total_tva': fees.fmt(t['tva_cents']),
        'total_ttc': fees.fmt(t['ttc_cents']), 'provisions_imputees': fees.fmt(t['deja_regle_cents']), 'canal': TRANSPORTS[route], 'declencheur': 'facturation'})
    desk.db.execute("UPDATE b53_documents SET delivery_op=?,state='transmission_en_cours',updated=? WHERE id=? AND delivery_op=''", (op['id'], _now(), doc_id))
    _event(desk, doc_id, 'transmission_preparee', {'operation': op['id'], 'trajet': route}, actor)
    desk.db.commit()
    return {'operation': op['id'], 'deja': False}


def sync_deliveries(desk):
    """Projection des statuts de transmission (opérations) sur les factures ; un dépôt n'est pas un règlement."""
    ensure_schema(desk)
    for r in desk.db.execute("SELECT id,delivery_op,state FROM b53_documents WHERE delivery_op<>'' AND state IN ('transmission_en_cours','deposee')").fetchall():
        op = desk.db.execute('SELECT state,remote_status,error FROM connexion_ops5652 WHERE id=?', (r['delivery_op'],)).fetchone()
        if not op:
            continue
        new = {'envoyee': 'deposee', 'terminee': 'deposee', 'refusee': 'rejetee', 'refusee_distante': 'rejetee', 'annulee': 'emise'}.get(op['state'])
        if new and new != r['state']:
            desk.db.execute('UPDATE b53_documents SET state=?,remote_status=?,delivery_op=CASE WHEN ?=\'emise\' THEN \'\' ELSE delivery_op END,updated=? WHERE id=?',
                            (new, op['remote_status'] or op['state'], new, _now(), r['id']))
            _event(desk, r['id'], 'statut_transmission', {'etat': new, 'distant': op['remote_status'], 'erreur': op['error']})
    desk.db.commit()


def mark_engagement(desk, actor, role, doc_id, state, version, proof=''):
    """Devis ou convention : envoyé, accepté, refusé, signé (preuve requise : document signé ou courriel d'accord confirmé par l'avocat)."""
    _require(desk, actor, role, 'facturation')
    d = get(desk, doc_id)
    allowed = {'devis': ('envoye', 'accepte', 'refuse', 'expire'), 'convention': ('envoye', 'en_signature', 'signe', 'resilie', 'remplace'),
               'lettre_mission': ('envoye', 'en_signature', 'signe', 'resilie', 'remplace')}.get(d['kind'], ())
    if state not in allowed:
        raise Stop('etat_document_invalide')
    if d['state'] not in ('approuve', 'envoye', 'en_signature', 'accepte', 'signe'):
        raise Stop('approbation_requise_ou_perimee')
    if state in ('signe', 'accepte') and not str(proof or '').strip():
        raise Stop('preuve_accord_requise')
    cur = desk.db.execute('UPDATE b53_documents SET state=?,version=version+1,updated=? WHERE id=? AND version=?', (state, _now(), doc_id, int(version)))
    if not cur.rowcount:
        raise Stop('version_en_conflit')
    if state == 'signe' and d['snapshot'].get('estimation'):
        fees.mark_signed(desk, d['snapshot']['estimation']['id'], d['snapshot']['totaux']['ht_cents'], '%s %s (%s)' % (KINDS[d['kind']], d['number'], str(proof)[:120]))
    if state == 'signe':
        desk.db.execute("UPDATE b53_documents SET state='remplace',updated=? WHERE matter=? AND kind=? AND id<>? AND state='signe'",
                        (_now(), d['matter'], d['kind'], doc_id))
    _event(desk, doc_id, 'etat_' + state, {'preuve': str(proof)[:300]}, actor)
    desk.db.commit()
    return get(desk, doc_id)


# ------------------------------------------------------------------------------------------------ vues
def documents(desk, matter='', kinds=None, limit=200):
    """Liste visible (``limit`` = taille de page ; ``None`` = tous les documents, pour les agrégats — 5.6.56, N20)."""
    ensure_schema(desk)
    from .membres5650 import viewer_hidden
    hidden = viewer_hidden() or frozenset()
    sql = 'SELECT * FROM b53_documents WHERE state<>\'abandonne\'' + (' AND matter=?' if matter else '') + ' ORDER BY updated DESC LIMIT ?'
    out = []
    names = {str(m['id']): (matter_display(m), str(m.get('client_name') or '')) for m in load_matters(desk.c)}
    page = -1 if limit is None else int(limit)
    for r in desk.db.execute(sql, ((str(matter), page) if matter else (page,))):
        if r['matter'] in hidden or (kinds and r['kind'] not in kinds):
            continue
        snap = json.loads(r['snapshot_json'])
        out.append({'id': r['id'], 'kind': r['kind'], 'kind_label': KINDS.get(r['kind'], r['kind']), 'subtype': r['subtype'], 'matter': r['matter'],
                    'matter_name': names.get(r['matter'], (r['matter'], ''))[0], 'client': names.get(r['matter'], ('', ''))[1], 'state': r['state'],
                    'state_label': STATES.get(r['state'], r['state']), 'number': r['number'] or '', 'issue_date': r['issue_date'],
                    'ht_cents': snap['totaux']['ht_cents'], 'ttc_cents': snap['totaux']['ttc_cents'], 'net_cents': snap['totaux']['net_a_payer_cents'],
                    'payment_state': r['payment_state'], 'payment_label': PAYMENT_STATES.get(r['payment_state'], ''), 'version': r['version'], 'updated': r['updated']})
    return out


def fees_hidden():
    """5.6.88 : droit fin « voir les honoraires » retiré au compte de la requête (lu par ``membres5650.gate``). La page Dossier n'est pas une route
    d'honoraires pour la passerelle : ce qu'elle affiche de la facturation doit le vérifier ici. Hors requête : faux."""
    from .membres5650 import ai_denied
    return 'factures' in ai_denied()


def matter_balance(desk, mid):
    """5.6.88 : solde à jour du dossier, pour l'en-tête de sa page : même calcul que le bloc « Honoraires et facturation » (factures émises
    moins avoirs émis moins règlements vérifiés), relu à chaque affichage, plus les impayés Invoice Ninja connus, jamais additionnés."""
    if fees_hidden():
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    _matter(desk, mid)
    docs = [x for x in documents(desk, mid, limit=None) if x['number'] and x['kind'] in ('facture', 'avoir')]
    due = sum(x['net_cents'] * (1 if x['kind'] == 'facture' else -1) for x in docs)
    paid = desk.db.execute('SELECT COALESCE(SUM(p.amount_cents),0) FROM b53_payments p JOIN b53_documents d ON d.id=p.document WHERE d.matter=? AND p.verified=1',
                           (str(mid),)).fetchone()[0]
    out = {'factures': len(docs), 'solde_cents': due - paid, 'lu_le': _now(), 'ninja': None}
    try:
        from . import time500
        from . import metier500 as m5
        m5.ensure_schema(desk)
        unpaid = time500.cached_unpaid(desk, mid)
        if unpaid['linked'] and unpaid['balance']:
            out['ninja'] = {'impayes_cents': fees.cents(Decimal(str(unpaid['balance'])))}
    except Exception:   # noqa: BLE001 — source facultative
        pass
    return out


def matter_summary(desk, mid):
    """Bloc « Honoraires et facturation » du dossier : convention applicable, budget, temps validés, déjà facturé, provisions encaissées,
    reste à facturer, solde connu et date de fraîcheur. Une lecture partielle est dite partielle, jamais « aucun impayé »."""
    ensure_schema(desk)
    _matter(desk, mid)
    partial = []
    conv = _active_convention(desk, mid)
    docs = documents(desk, mid, limit=None)                    # 5.6.56 (N20) : totaux sur l'ensemble, la liste reste paginée à l'affichage
    issued = [x for x in docs if x['kind'] == 'facture' and x['number']]
    credits = [x for x in docs if x['kind'] == 'avoir' and x['number']]
    billed_ht = sum(x['ht_cents'] for x in issued) - sum(x['ht_cents'] for x in credits)
    paid = desk.db.execute("SELECT COALESCE(SUM(p.amount_cents),0) FROM b53_payments p JOIN b53_documents d ON d.id=p.document WHERE d.matter=? AND p.verified=1",
                           (str(mid),)).fetchone()[0]
    provisions_paid = sum(x['ttc_cents'] for x in issued if x['subtype'] == 'provision' and x['payment_state'] == 'reglee')
    provisions_billed = sum(x['ttc_cents'] for x in issued if x['subtype'] == 'provision')
    due = sum(x['net_cents'] for x in issued) - sum(x['net_cents'] for x in credits)
    try:
        from . import time500
        t = time500.summary(desk, mid)
        validated, budget, level = t['amount_cents'], t['budget_cents'], t['level']
    except Exception:   # noqa: BLE001
        validated, budget, level = None, None, ''
        partial.append('temps passés')
    to_bill = None
    if conv:
        to_bill = max(0, conv['snapshot']['totaux']['ht_cents'] - billed_ht) if conv['subtype'] != 'temps' else (
            max(0, (validated or 0) - billed_ht) if validated is not None else None)
    return {'convention': {'id': conv['id'], 'numero': conv['number'], 'etat': conv['state_label'], 'version': conv['version'],
                           'montant_ht_cents': conv['snapshot']['totaux']['ht_cents'], 'mode': conv['subtype']} if conv else None,
            'budget_cents': budget, 'niveau_budget': level, 'temps_valides_cents': validated, 'deja_facture_ht_cents': billed_ht,
            'provisions_encaissees_cents': provisions_paid, 'provisions_facturees_cents': provisions_billed, 'reste_a_facturer_ht_cents': to_bill, 'solde_connu_cents': due - paid,
            'synchronise_le': _now(), 'lecture_partielle': partial, 'documents': docs[:12]}


# ------------------------------------------------------------------------------------------------ propositions de l'agent (« À préparer »)
SUGGESTIONS = {'sans_convention': ('Mission nouvelle sans convention', 'Relire la convention'),
               'temps_a_facturer': ('Temps validés non facturés', 'Préparer la facture'),
               'provision_prevue': ('Provision prévue par la convention', 'Préparer la facture de provision'),
               'budget_proche': ('Budget presque atteint', 'Préparer l’information du client')}


def suggestions(desk, matters=None, refresh=True):
    """Propositions de préparation, avec leur déclencheur, leur source et le choix attendu. Clé unique (dossier, événement, version de
    convention, phase, type) : une proposition refusée ou reportée ne réapparaît pas à chaque passage."""
    ensure_schema(desk)
    from .membres5650 import viewer_hidden
    from . import facturation5655 as scope55                   # 5.6.55 : périmètre des dossiers clients
    if refresh:                                                # 5.6.100 (intégration, R05) : lecture seule (Aujourd'hui) : aucune écriture
        scope55.note_seen(desk)
    clients = {str(m['id']) for m in scope55.client_matters(desk)}
    hidden = viewer_hidden() or frozenset()
    all_matters = [m for m in load_matters(desk.c) if str(m['id']) not in hidden and str(m['id']) in clients
                   and (matters is None or str(m['id']) in matters)]
    if refresh:
        now = _now()
        for m in all_matters[:300]:
            mid = str(m['id'])
            conv = _active_convention(desk, mid)
            found = []
            if not conv and scope55.is_new(desk, mid) and not desk.db.execute("SELECT 1 FROM b53_documents WHERE matter=? AND kind IN ('convention','lettre_mission') AND state NOT IN ('abandonne')",
                                                (mid,)).fetchone() and str(m.get('status') or 'active') not in ('archive', 'clos', 'archived'):
                found.append(('sans_convention', '', None, {'raison': 'Aucune convention ni lettre de mission enregistrée pour ce dossier.'}))
            entries = billable_time(desk, mid)
            if entries:
                amount = sum(int(e['amount_cents']) for e in entries)
                found.append(('temps_a_facturer', 'temps:%d' % len(entries), amount, {'raison': '%d temps validé(s) non facturé(s) : %s HT.' % (len(entries), fees.fmt(amount)),
                                                                                    'source': 'Cabinet › Temps et honoraires'}))
            if conv and conv['state'] == 'signe' and conv['snapshot'].get('provision_pct') and not desk.db.execute(
                    "SELECT 1 FROM b53_documents WHERE matter=? AND kind='facture' AND subtype='provision' AND state<>'abandonne'", (mid,)).fetchone():
                amount = fees.provision(conv['snapshot']['totaux']['ht_cents'], conv['snapshot']['provision_pct'])
                found.append(('provision_prevue', 'convention:%s:v%s' % (conv['id'], conv['version']), amount,
                              {'raison': 'La convention %s prévoit une provision de %s %%.' % (conv['number'], conv['snapshot']['provision_pct']), 'source': conv['number']}))
            try:
                from . import time500
                t = time500.summary(desk, mid)
                if t['level'] in ('proche', 'depasse'):
                    found.append(('budget_proche', 'budget:%s' % t['level'], t['amount_cents'], {'raison': '%s %% du budget consommé.' % t['ratio_pct'],
                                                                                               'source': 'Cabinet › Temps et honoraires'}))
            except Exception:   # noqa: BLE001
                pass
            for kind, event, amount, trig in found:
                key = hashlib.sha256('|'.join((mid, kind, event)).encode()).hexdigest()[:32]
                desk.db.execute('INSERT INTO b53_suggestions(key,matter,kind,trigger_json,amount_cents,state,created,updated) VALUES(?,?,?,?,?,?,?,?) '
                                'ON CONFLICT(key) DO UPDATE SET amount_cents=excluded.amount_cents,trigger_json=excluded.trigger_json,updated=excluded.updated',
                                (key, mid, kind, json.dumps(trig, ensure_ascii=False), amount, 'proposee', now, now))
        desk.db.commit()
    names = {str(m['id']): (matter_display(m), str(m.get('client_name') or '')) for m in all_matters}
    today = _today(desk).isoformat()
    out = []
    for r in desk.db.execute("SELECT * FROM b53_suggestions WHERE state='proposee' OR (state='reportee' AND until<=?) ORDER BY updated DESC LIMIT 100", (today,)):
        if r['matter'] not in names:
            continue
        title, action = SUGGESTIONS[r['kind']]
        out.append({'key': r['key'], 'matter': r['matter'], 'matter_name': names[r['matter']][0], 'client': names[r['matter']][1], 'kind': r['kind'],
                    'titre': title, 'action': action, 'declencheur': json.loads(r['trigger_json']), 'montant_cents': r['amount_cents']})
    return out


def decide_suggestion(desk, actor, role, key, decision, until=''):
    _require(desk, actor, role, 'facturation')
    row = desk.db.execute('SELECT * FROM b53_suggestions WHERE key=?', (str(key),)).fetchone()
    if not row:
        raise Stop('element_absent')
    _matter(desk, row['matter'])
    if decision not in ('refusee', 'reportee', 'traitee'):
        raise Stop('decision_file_invalide')
    if decision == 'reportee':
        until = str(until or (_today(desk) + timedelta(days=7)).isoformat())[:10]
    desk.db.execute('UPDATE b53_suggestions SET state=?,until=?,updated=? WHERE key=?', (decision, until or '', _now(), key))
    desk.db.commit()
    return {'key': key, 'state': decision}


def queue_items(desk, prefix='', actor='cabinet', role='administrateur'):
    """File unique « À décider / À relire » : documents à approuver ou émettre et propositions de l'agent (sans copie d'état)."""
    try:
        ensure_schema(desk)
        items = []
        for d in documents(desk, limit=60):
            if d['state'] in ('a_controler', 'approuve') and not d['number'] or (d['kind'] in ('facture', 'avoir') and d['state'] == 'approuve'):
                items.append({'class': 'engagement', 'object': 'facturation:' + d['id'], 'revision': d['updated'], 'matter': d['matter'], 'matter_name': d['matter_name'],
                              'title': '%s %s — %s (%s)' % (d['kind_label'], d['number'] or 'brouillon', fees.fmt(d['ttc_cents']), d['state_label']),
                              'consequence': 'Document financier : relire, approuver ou émettre (droit « facturation »).',
                              'href': prefix + '/facturation?document=' + d['id'], 'choices': ('ouvrir',)})
        for s in suggestions(desk, refresh=False)[:20]:
            items.append({'class': 'decision', 'object': 'proposition:' + s['key'], 'revision': s['key'], 'matter': s['matter'], 'matter_name': s['matter_name'],
                          'title': '%s — %s' % (s['titre'], s['declencheur'].get('raison', '')), 'consequence': s['action'],
                          'href': prefix + '/facturation?vue=tableau#prop-' + s['key'], 'choices': ('ouvrir',)})
        return items
    except Stop:
        return []

"""5.6.120 (lot QC, cahier Québec § 5 et § 15.5) : taxes canadiennes d'une facture — TPS, TVQ ou TVH selon le lieu de fourniture.

Principes :

- **Le code calcule, jamais l'IA.** L'IA peut proposer une facture ; les taxes sont calculées ici, de façon reproductible (``calculer``).
- **Lieu de fourniture déterminé PAR FACTURE**, à partir du client et du service (``lieu_fourniture``), avec le motif affiché. Jamais par la
  seule adresse du cabinet : la province du cabinet n'entre dans aucun calcul. Sans élément suffisant, la facture reste bloquée avec une
  question précise (``QUESTIONS``). Règles retenues (toutes **à revérifier** par un professionnel québécois, voir
  ``quebec-sources-2026-12-08.md``, § 5 et « Points non confirmés ») :
    * service général (conseil, services professionnels) : province de l'adresse du client ;
    * service rendu dans un litige devant un tribunal canadien : province du tribunal ;
    * service lié à un immeuble : province de l'immeuble ;
    * client établi hors du Canada : détaxation à qualifier par l'avocat (fondement exigé), ou fourniture taxable confirmée.
- **Taux datés** dans la table versionnée ``taxes56120_taux`` (code, province, taux, date de début, date de fin, source, statut), jamais en
  dur dans le calcul. Seuls les taux dont la source figure dans ``quebec-sources-2026-12-08.md`` sont inscrits d'office (``SEMENCES``) :
  TPS 5 % et TVQ 9,975 % (Revenu Québec, [V]). **Aucun taux de TVH n'est inscrit** (aucune source vérifiée) : une fourniture en province
  harmonisée reste bloquée jusqu'à l'inscription du taux, avec sa source, par un administrateur. Une ligne n'est jamais modifiée : une
  correction inscrit une nouvelle ligne qui REMPLACE l'ancienne (``remplace_par``, journalisé).
- **Arrondi documenté** (``ARRONDI``) : chaque taxe est calculée sur la base taxable agrégée de la facture (somme des lignes taxables, en
  cents), au taux de la ligne datée, puis arrondie au cent le plus proche, la moitié vers le haut (``ROUND_HALF_UP``). La TVQ est calculée
  sur le prix hors TPS (pas de taxe sur la taxe, Revenu Québec). Méthode à faire valider par un comptable.
- **Inscriptions** reprises de ``profil56120`` (numéros TPS, TVQ, TVH du profil du cabinet). Sans numéro : la facture est bloquée, sauf si
  l'avocat confirme le statut de petit fournisseur non inscrit (aucune taxe perçue, mention sur la facture).
- **Mentions** selon le total taxes comprises (Revenu Québec, page du 2026-07-20, [V]) : numéros d'inscription à partir de 100 $ ; nom de
  l'acheteur, modalités de paiement et description à partir de 500 $ (``exigences``).
- **Débours** : traitement fiscal à confirmer avec un comptable ([À revérifier]) — chaque ligne de débours est qualifiée par l'avocat
  (engagé comme mandataire du client, non taxable ; ou refacturé, taxable) ; sans qualification, la facture est bloquée.

Le régime suit le droit du CABINET (``juridiction56120.droit_cabinet``) : un cabinet de droit français garde la TVA française
(``fiscal5653``), inchangée.
"""
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html import escape as e
import json
import re
import secrets

from .common import Stop

SCHEMA = '''CREATE TABLE IF NOT EXISTS taxes56120_taux(id TEXT PRIMARY KEY, code TEXT NOT NULL, province TEXT NOT NULL, taux TEXT NOT NULL,
  date_debut TEXT NOT NULL, date_fin TEXT NOT NULL DEFAULT '', base TEXT NOT NULL DEFAULT 'prix', source_libelle TEXT NOT NULL, source_url TEXT NOT NULL,
  statut TEXT NOT NULL, note TEXT NOT NULL DEFAULT '', inscrit_par TEXT NOT NULL, inscrit_le TEXT NOT NULL, remplace TEXT NOT NULL DEFAULT '',
  remplace_par TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS taxes56120_taux_code ON taxes56120_taux(code, province, date_debut);'''
EXPORT = (('factures', 'taux_de_taxes_dates', 'taxes56120_taux', 'desk.sqlite3', None),)

VERIFIE_LE = '2026-12-08'   # date de consultation des sources (quebec-sources-2026-12-08.md)
CODES = {'TPS': 'TPS', 'TVQ': 'TVQ', 'TVH': 'TVH'}
LIBELLES_CODES = {'TPS': 'TPS (taxe sur les produits et services)', 'TVQ': 'TVQ (taxe de vente du Québec)', 'TVH': 'TVH (taxe de vente harmonisée)'}
STATUTS = {'verifie': 'vérifié sur la source officielle', 'a_reverifier': 'à revérifier'}
SOURCE_RQ_CALCUL = ('Revenu Québec, « Calcul des taxes » (page datée du 2021-04-12, consultée le 2026-12-08)',
                    'https://www.revenuquebec.ca/fr/entreprises/taxes/tpstvh-et-tvq/perception-de-la-tps-et-de-la-tvq/calcul-des-taxes/')
SOURCE_RQ_FACTURES = ('Revenu Québec, « Préparation des factures » (mise à jour du 2026-07-20, consultée le 2026-12-08)',
                      'https://www.revenuquebec.ca/fr/entreprises/taxes/tpstvh-et-tvq/perception-de-la-tps-et-de-la-tvq/preparation-des-factures/')
NOTE_DEBUT = ('Date de début = date de la page source : le taux s’appliquait déjà auparavant, la période antérieure n’est pas inscrite '
              '(une facture antérieure reste bloquée).')
# Seuls les taux dont la source est dans quebec-sources-2026-12-08.md (§ 5.1, [V]). Aucune TVH : aucune source vérifiée.
SEMENCES = (
    {'id': 'TPS-CA-2021-04-12', 'code': 'TPS', 'province': 'CA', 'taux': '5', 'date_debut': '2021-04-12', 'date_fin': '', 'base': 'prix',
     'source_libelle': SOURCE_RQ_CALCUL[0], 'source_url': SOURCE_RQ_CALCUL[1], 'statut': 'verifie', 'note': NOTE_DEBUT},
    {'id': 'TVQ-QC-2021-04-12', 'code': 'TVQ', 'province': 'QC', 'taux': '9.975', 'date_debut': '2021-04-12', 'date_fin': '', 'base': 'prix_hors_tps',
     'source_libelle': SOURCE_RQ_CALCUL[0], 'source_url': SOURCE_RQ_CALCUL[1], 'statut': 'verifie',
     'note': NOTE_DEBUT + ' La TVQ est calculée sur le prix de vente hors TPS.'},
)
BASES = {'prix': 'prix hors taxes', 'prix_hors_tps': 'prix hors TPS (pas de taxe sur la taxe)'}
# Taxes perçues selon la province du lieu de fourniture. Québec : vérifié (Revenu Québec). Autres provinces : classement à revérifier ; la
# TVH ne s'applique qu'avec un taux inscrit et sourcé ; une taxe de vente provinciale distincte (TVP) n'est pas prise en charge par AxiorHub.
REGIMES = {
    'QC': {'taxes': ('TPS', 'TVQ'), 'statut': 'verifie'},
    'ON': {'taxes': ('TVH',), 'statut': 'a_reverifier'}, 'NB': {'taxes': ('TVH',), 'statut': 'a_reverifier'},
    'NS': {'taxes': ('TVH',), 'statut': 'a_reverifier'}, 'NL': {'taxes': ('TVH',), 'statut': 'a_reverifier'},
    'PE': {'taxes': ('TVH',), 'statut': 'a_reverifier'},
    'AB': {'taxes': ('TPS',), 'statut': 'a_reverifier'}, 'NT': {'taxes': ('TPS',), 'statut': 'a_reverifier'},
    'NU': {'taxes': ('TPS',), 'statut': 'a_reverifier'}, 'YT': {'taxes': ('TPS',), 'statut': 'a_reverifier'},
    'BC': {'taxes': ('TPS',), 'statut': 'a_reverifier', 'tvp': True}, 'MB': {'taxes': ('TPS',), 'statut': 'a_reverifier', 'tvp': True},
    'SK': {'taxes': ('TPS',), 'statut': 'a_reverifier', 'tvp': True},
}
NATURES = {'general': 'Conseil ou services professionnels généraux', 'litige': 'Services rendus dans un litige devant un tribunal canadien',
           'immeuble': 'Service lié à un immeuble'}
HORS_CANADA = {'detaxe': 'Fourniture détaxée (qualifiée par l’avocat, fondement à indiquer)', 'taxable': 'Fourniture taxable au Canada (confirmée)'}
TRAITEMENTS = {'taxable': 'Taxable', 'non_taxable': 'Non taxable (débours engagé comme mandataire du client)'}
ARRONDI = ('Chaque taxe est calculée sur la base taxable agrégée de la facture (somme des lignes taxables, en cents), puis arrondie au cent le '
           'plus proche, la moitié vers le haut ; la TVQ est calculée sur le prix hors TPS. Méthode à faire valider par un comptable.')
REGLE_A_REVERIFIER = ('Règle de lieu de fourniture appliquée par AxiorHub à faire confirmer par un professionnel québécois (comptable ou avocat) : '
                      'à revérifier.')
SEUIL_NUMEROS_CENTS = 10000      # 100 $ taxes comprises : numéros d'inscription TPS et TVQ (Revenu Québec, 2026-07-20)
SEUIL_ACHETEUR_CENTS = 50000     # 500 $ : nom de l'acheteur, modalités de paiement, description

QUESTIONS = {
    'nature': 'Quelle est la nature du service facturé : conseil ou services professionnels généraux, services rendus dans un litige devant un '
              'tribunal canadien, ou service lié à un immeuble ? Elle commande le lieu de fourniture.',
    'province_client': 'Dans quelle province ou quel territoire se trouve l’adresse du client ? Indiquez-la sur la fiche du client ou sur la facture '
                       '(le lieu de fourniture n’est jamais déduit de l’adresse du cabinet).',
    'pays_client': 'Le client est-il établi au Canada ? Indiquez son pays (et sa province) sur la fiche du client.',
    'pays_province': 'La fiche du client indique un pays hors du Canada et une province canadienne : corrigez l’un des deux.',
    'province_tribunal': 'Dans quelle province siège le tribunal saisi du litige ? Indiquez-la sur la facture ou dans le profil territorial du dossier.',
    'province_immeuble': 'Dans quelle province se trouve l’immeuble ? Indiquez-la sur la facture.',
    'hors_canada': 'Client établi hors du Canada : la fourniture est-elle détaxée (indiquez le fondement) ou taxable au Canada ? Qualification à faire '
                   'par l’avocat.',
    'fondement_detaxe': 'Indiquez le fondement de la détaxation (disposition applicable) : il figure sur la facture.',
    'province_inconnue': 'Province ou territoire inconnu : choisissez une province canadienne.',
    'tvp': 'Fourniture en Colombie-Britannique, au Manitoba ou en Saskatchewan : une taxe de vente provinciale distincte peut s’appliquer, et '
           'AxiorHub ne la calcule pas. Confirmez sur la facture qu’elle est sans objet, ou préparez la facture hors d’AxiorHub.',
    'inscription_tps': 'Le profil du cabinet n’indique aucun numéro d’inscription à la TPS ou à la TVH : indiquez-le (Paramètres › Cabinet), ou '
                       'confirmez sur la facture que le cabinet est un petit fournisseur non inscrit (aucune taxe perçue).',
    'inscription_tvq': 'Le profil du cabinet n’indique aucun numéro d’inscription à la TVQ : indiquez-le (Paramètres › Cabinet) avant de facturer '
                       'une fourniture au Québec.',
    'petit_fournisseur_contradiction': 'Le cabinet est déclaré petit fournisseur non inscrit, mais son profil porte un numéro d’inscription : '
                                       'retirez l’un des deux.',
}
MESSAGES = {
    'taxes56120_role_insuffisant': 'Seul un administrateur peut inscrire un taux de taxe.',
    'taxes56120_code_invalide': 'Taxe inconnue : choisissez TPS, TVQ ou TVH.',
    'taxes56120_province_invalide': 'Province invalide : la TPS s’inscrit pour tout le Canada (CA), la TVQ pour le Québec (QC), la TVH pour une province.',
    'taxes56120_taux_invalide': 'Taux invalide : un pourcentage entre 0 et 100, avec au plus trois décimales.',
    'taxes56120_date_invalide': 'Date invalide : format AAAA-MM-JJ, et la date de fin ne précède pas la date de début.',
    'taxes56120_source_requise': 'La source est obligatoire : son libellé et son adresse (https) figurent avec le taux.',
    'taxes56120_statut_invalide': 'Statut invalide : « vérifié sur la source officielle » ou « à revérifier ».',
    'taxes56120_chevauchement': 'Ce taux chevauche une période déjà inscrite pour la même taxe et la même province : remplacez la ligne existante '
                                'au lieu d’en ajouter une seconde.',
    'taxes56120_remplacement_absent': 'La ligne à remplacer n’existe pas ou est déjà remplacée.',
    'taxes56120_province_client_invalide': 'Province du client inconnue : choisissez une province ou un territoire du Canada.',
    'taxes56120_cle_requise': 'Demande incomplète : rechargez la page.',
    'taxes56120_cle_deja_utilisee': 'Cette demande a déjà servi avec un autre contenu : rechargez la page. Rien n’a été inscrit.',
}

_PRETS = set()


def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    """Table additive des taux datés ; semences inscrites une fois (``INSERT OR IGNORE`` : une ligne remplacée n'est jamais réécrite)."""
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    for s in SEMENCES:
        desk.db.execute('INSERT OR IGNORE INTO taxes56120_taux(id,code,province,taux,date_debut,date_fin,base,source_libelle,source_url,statut,note,inscrit_par,'
                        'inscrit_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (s['id'], s['code'], s['province'], s['taux'], s['date_debut'], s['date_fin'], s['base'], s['source_libelle'], s['source_url'],
                         s['statut'], s['note'], 'AxiorHub (sources du 2026-12-08)', VERIFIE_LE + 'T00:00:00+00:00'))
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


# ------------------------------------------------------------------------------------------------ table des taux datés
def _jour(v):
    t = str(v or '').strip()[:10]
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError:
        raise Stop('taxes56120_date_invalide') from None


def taux(desk, actifs_seulement=False):
    """Lignes de la table (copie), les plus récentes d'abord ; ``actifs_seulement`` : sans les lignes remplacées."""
    ensure_schema(desk)
    sql = 'SELECT * FROM taxes56120_taux' + (" WHERE remplace_par=''" if actifs_seulement else '') + ' ORDER BY code, province, date_debut DESC'
    return [dict(r) for r in desk.db.execute(sql)]


def taux_en_vigueur(desk, code, province, jour):
    """Ligne active applicable au jour donné (``None`` si aucune) ; plusieurs lignes actives sur le même jour : ``Stop`` (données à corriger)."""
    ensure_schema(desk)
    j = _jour(jour)
    rows = [dict(r) for r in desk.db.execute("SELECT * FROM taxes56120_taux WHERE code=? AND province=? AND remplace_par='' AND date_debut<=? "
                                             "AND (date_fin='' OR date_fin>=?)", (code, province, j, j))]
    if len(rows) > 1:
        raise Stop('taxes56120_chevauchement')
    return rows[0] if rows else None


def _taux_ok(v):
    try:
        d = Decimal(str(v).strip().replace(',', '.'))
    except (InvalidOperation, ValueError):
        raise Stop('taxes56120_taux_invalide') from None
    if not d.is_finite() or d < 0 or d >= 100 or d.as_tuple().exponent < -3:
        raise Stop('taxes56120_taux_invalide')
    return format(d.normalize(), 'f')


def inscrire_taux(desk, owner, role, data):
    """Administrateur : nouvelle ligne datée et sourcée. ``remplace`` : identifiant de la ligne remplacée (seule écriture sur une ligne
    existante : ``remplace_par``), journalisé. Aucune ligne n'est supprimée ni modifiée en place."""
    if role != 'administrateur':
        raise Stop('taxes56120_role_insuffisant')
    ensure_schema(desk)
    cle = str(data.get('cle') or '')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', cle):
        raise Stop('taxes56120_cle_requise')
    code = str(data.get('code') or '').strip().upper()
    if code not in CODES:
        raise Stop('taxes56120_code_invalide')
    prov = str(data.get('province') or '').strip().upper()
    from .identites56120 import PROVINCES
    if (code == 'TPS' and prov != 'CA') or (code == 'TVQ' and prov != 'QC') or (code == 'TVH' and prov not in PROVINCES):
        raise Stop('taxes56120_province_invalide')
    t = _taux_ok(data.get('taux'))
    debut = _jour(data.get('date_debut'))
    fin = _jour(data.get('date_fin')) if str(data.get('date_fin') or '').strip() else ''
    if fin and fin < debut:
        raise Stop('taxes56120_date_invalide')
    lib = re.sub(r'\s+', ' ', str(data.get('source_libelle') or '')).strip()[:300]
    url = str(data.get('source_url') or '').strip()[:500]
    if not lib or not re.fullmatch(r'https://[^\s<>"]{4,490}', url):
        raise Stop('taxes56120_source_requise')
    statut = str(data.get('statut') or '')
    if statut not in STATUTS:
        raise Stop('taxes56120_statut_invalide')
    note = re.sub(r'\s+', ' ', str(data.get('note') or '')).strip()[:400]
    base = 'prix_hors_tps' if code == 'TVQ' else 'prix'
    contenu = {'code': code, 'province': prov, 'taux': t, 'date_debut': debut, 'date_fin': fin, 'source_libelle': lib, 'source_url': url, 'statut': statut,
               'note': note, 'remplace': str(data.get('remplace') or '')}
    ancien = desk.db.execute('SELECT * FROM taxes56120_taux WHERE inscrit_par=? AND cle=?', (str(owner or ''), cle)).fetchone()
    if ancien:
        if all(str(ancien[k]) == str(v) for k, v in contenu.items()):
            return {'id': ancien['id'], 'message': 'Taux inscrit.'}
        raise Stop('taxes56120_cle_deja_utilisee')
    remplace = contenu['remplace']
    if remplace:
        r = desk.db.execute("SELECT * FROM taxes56120_taux WHERE id=? AND remplace_par=''", (remplace,)).fetchone()
        if not r or r['code'] != code or r['province'] != prov:
            raise Stop('taxes56120_remplacement_absent')
    for r in desk.db.execute("SELECT * FROM taxes56120_taux WHERE code=? AND province=? AND remplace_par='' AND id<>?", (code, prov, remplace)):
        if r['date_debut'] <= (fin or '9999-12-31') and debut <= (r['date_fin'] or '9999-12-31'):
            raise Stop('taxes56120_chevauchement')
    from .pause5629 import checkpoint
    checkpoint(desk)
    ident = '%s-%s-%s-%s' % (code, prov, debut, secrets.token_hex(3))
    desk.db.execute('INSERT INTO taxes56120_taux(id,code,province,taux,date_debut,date_fin,base,source_libelle,source_url,statut,note,inscrit_par,inscrit_le,'
                    'remplace,cle) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, code, prov, t, debut, fin, base, lib, url, statut, note, str(owner or '')[:120], _maintenant(), remplace, cle))
    if remplace:
        desk.db.execute("UPDATE taxes56120_taux SET remplace_par=? WHERE id=? AND remplace_par=''", (ident, remplace))
    desk.db.commit()
    desk.audit('taxes56120_taux', {'id': ident, 'code': code, 'province': prov, 'taux': t, 'debut': debut, 'fin': fin, 'statut': statut, 'remplace': remplace,
                                   'owner': owner})
    return {'id': ident, 'message': 'Taux inscrit.'}


# ------------------------------------------------------------------------------------------------ lieu de fourniture
def _prov(v):
    from .identites56120 import PROVINCES
    c = str(v or '').strip().upper()
    return c if c in PROVINCES else ''


def _libelle_province(code):
    from .identites56120 import PROVINCES
    return PROVINCES.get(code, (code,))[0]


def contexte(desk, matter, client, choix):
    """Éléments du lieu de fourniture d'une facture, chacun avec sa SOURCE : la facture (saisie de l'avocat), la fiche du client, le profil
    territorial du dossier, le profil du cabinet (inscriptions seulement). Rien n'est tiré de l'adresse du cabinet."""
    from . import profil56120 as P
    choix = choix if isinstance(choix, dict) else {}
    client = client or {}
    pd = P.profil_dossier(desk, matter) if matter else dict(P.VIDE_DOSSIER)
    pc = P.profil_cabinet(desk)
    sources = {}

    def pris(cle, *candidats):
        for valeur, source in candidats:
            if valeur:
                sources[cle] = source
                return valeur
        return ''
    pays = pris('client_pays', (str(client.get('country') or '').strip().upper()[:2], 'fiche du client'),
                (str(pd.get('client_pays') or '').strip().upper(), 'profil territorial du dossier'))
    brut_prov = str(choix.get('province_client') or client.get('province') or pd.get('client_province') or '').strip()
    province_client = pris('client_province', (_prov(choix.get('province_client')), 'facture'), (_prov(client.get('province')), 'fiche du client'),
                           (_prov(pd.get('client_province')), 'profil territorial du dossier'))
    tribunal = pris('province_tribunal', (_prov(choix.get('province_tribunal')), 'facture'),
                    (_prov(pd.get('territoire')) if not pd.get('sans_juridiction') else '', 'profil territorial du dossier'))
    immeuble = pris('province_immeuble', (_prov(choix.get('province_immeuble')), 'facture'))
    nature = str(choix.get('nature') or '')
    if nature in NATURES:
        sources['nature'] = 'facture'
    elif pd.get('sans_juridiction'):
        nature, sources['nature'] = 'general', 'profil territorial du dossier (dossier de conseil, sans juridiction)'
    else:
        nature = ''
    ins = pc.get('inscriptions') or {}
    return {'nature': nature, 'client_pays': pays, 'client_province': province_client, 'province_saisie_inconnue': bool(brut_prov and not province_client),
            'province_tribunal': tribunal, 'province_immeuble': immeuble, 'hors_canada': str(choix.get('hors_canada') or ''),
            'fondement_detaxe': re.sub(r'\s+', ' ', str(choix.get('fondement_detaxe') or '')).strip()[:300],
            'petit_fournisseur': choix.get('petit_fournisseur') in (True, 'true', 'on', '1', 1),
            'tvp_sans_objet': choix.get('tvp_sans_objet') in (True, 'true', 'on', '1', 1),
            'inscriptions': {'tps': str(ins.get('tps') or ''), 'tvq': str(ins.get('tvq') or ''), 'tvh': str(ins.get('tvh') or '')}, 'sources': sources}


def lieu_fourniture(ctx):
    """{'province', 'regle', 'motif', 'detaxe', 'bloquants'} ; ``province`` vide si le lieu ne peut pas être déterminé (questions précises)."""
    q = []
    src = ctx.get('sources') or {}
    out = {'province': '', 'regle': '', 'motif': '', 'detaxe': False, 'bloquants': q}
    if ctx.get('province_saisie_inconnue'):
        q.append(QUESTIONS['province_inconnue'])
    nature = ctx.get('nature') or ''
    if nature not in NATURES:
        q.append(QUESTIONS['nature'])
        return out
    pays, pc = ctx.get('client_pays') or '', ctx.get('client_province') or ''
    if pays and pays != 'CA' and pc:
        q.append(QUESTIONS['pays_province'])
        return out
    hors = bool(pays and pays != 'CA')
    if hors:
        choix = ctx.get('hors_canada') or ''
        if choix == 'detaxe':
            if not ctx.get('fondement_detaxe'):
                q.append(QUESTIONS['fondement_detaxe'])
                return out
            out.update(detaxe=True, regle='hors_canada_detaxe',
                       motif='Client établi hors du Canada (%s, d’après la %s) : fourniture détaxée selon la qualification de l’avocat (fondement : %s).' % (
                           pays, src.get('client_pays', 'fiche du client'), ctx['fondement_detaxe']))
            return out
        if choix != 'taxable':
            q.append(QUESTIONS['hors_canada'])
            return out
    if nature == 'general':
        if hors:
            q.append(QUESTIONS['hors_canada'] if not pc else QUESTIONS['pays_province'])
            return out
        if not pc:
            q.append(QUESTIONS['province_client'] if pays == 'CA' or not pays else QUESTIONS['pays_client'])
            return out
        out.update(province=pc, regle='adresse_client', motif='%s — règle générale : province de l’adresse du client (%s).' % (
            _libelle_province(pc), src.get('client_province', 'fiche du client')))
    elif nature == 'litige':
        p = ctx.get('province_tribunal') or ''
        if not p:
            q.append(QUESTIONS['province_tribunal'])
            return out
        out.update(province=p, regle='tribunal', motif='%s — services rendus dans un litige : province du tribunal (%s).' % (
            _libelle_province(p), src.get('province_tribunal', 'facture')))
    else:
        p = ctx.get('province_immeuble') or ''
        if not p:
            q.append(QUESTIONS['province_immeuble'])
            return out
        out.update(province=p, regle='immeuble', motif='%s — service lié à un immeuble : province de l’immeuble (%s).' % (
            _libelle_province(p), src.get('province_immeuble', 'facture')))
    if hors:
        out['motif'] += ' Client établi hors du Canada : fourniture taxable confirmée par l’avocat.'
    return out


# ------------------------------------------------------------------------------------------------ calcul
def arrondi_cents(base_cents, taux_pct):
    """Montant de taxe en cents : base × taux / 100, arrondi au cent, moitié vers le haut (méthode ``ARRONDI``)."""
    return int((Decimal(int(base_cents)) * Decimal(str(taux_pct)) / Decimal(100)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _taxable(ligne):
    if ligne.get('nature') == 'debours':
        return ligne.get('traitement_taxes') == 'taxable'
    return ligne.get('traitement_taxes') != 'non_taxable'


def calculer(desk, lignes, ctx, jour):
    """Calcul reproductible des taxes d'une facture. ``lignes`` : lignes calculées de ``facturation5653`` (``montant_ht_cents``, ``nature``,
    ``libelle``, ``traitement_taxes``) ; ``ctx`` : ``contexte(...)`` ; ``jour`` : date de la facture (AAAA-MM-JJ) qui choisit les taux datés.
    Retour : {'lieu', 'taxes': [...], 'total_cents', 'base_taxable_cents', 'base_non_taxable_cents', 'mentions', 'bloquants',
    'avertissements', 'taux_ids', 'arrondi', 'contexte'} — ``bloquants`` non vide : la facture ne s'émet pas."""
    blo, avert, mentions = [], [], []
    lieu = lieu_fourniture(ctx)
    blo.extend(lieu['bloquants'])
    for l in lignes:
        if l.get('nature') == 'debours' and l.get('traitement_taxes') not in TRAITEMENTS:
            blo.append('Débours « %s » : précisez s’il est engagé comme mandataire du client (non taxable) ou refacturé (taxable) ; traitement à '
                       'confirmer avec votre comptable.' % l.get('libelle', ''))
        elif l.get('nature') != 'debours' and l.get('traitement_taxes') == 'non_taxable':
            blo.append('Ligne « %s » : seule une ligne de débours peut être non taxable ; la détaxation d’une facture se qualifie au niveau de la '
                       'facture (client hors du Canada).' % l.get('libelle', ''))
    base = sum(int(l['montant_ht_cents']) for l in lignes if _taxable(l))
    hors_base = sum(int(l['montant_ht_cents']) for l in lignes if not _taxable(l))
    if hors_base:
        mentions.append('Débours engagés au nom et pour le compte du client : non taxables.')
    ins = ctx.get('inscriptions') or {}
    taxes, ids = [], []
    regime = {}
    if lieu['detaxe']:
        mentions.append('Fourniture détaxée (client établi hors du Canada) — fondement : %s.' % ctx.get('fondement_detaxe'))
    elif lieu['province']:
        regime = REGIMES.get(lieu['province']) or {}
        if regime.get('statut') == 'a_reverifier':
            avert.append('Taxes perçues en %s (%s) : classement de la province à revérifier par un professionnel.' % (
                _libelle_province(lieu['province']), ', '.join(regime.get('taxes') or ())))
        if regime.get('tvp') and not ctx.get('tvp_sans_objet'):
            blo.append(QUESTIONS['tvp'])
        if ctx.get('petit_fournisseur'):
            if any(ins.get(k) for k in ('tps', 'tvq', 'tvh')):
                blo.append(QUESTIONS['petit_fournisseur_contradiction'])
            mentions.append('Fournisseur non inscrit aux fichiers de la TPS et de la TVQ (petit fournisseur) : aucune taxe n’est perçue.')
        else:
            codes = regime.get('taxes') or ()
            if not (ins.get('tps') or ins.get('tvh')):
                blo.append(QUESTIONS['inscription_tps'])
            if 'TVQ' in codes and not ins.get('tvq'):
                blo.append(QUESTIONS['inscription_tvq'])
            for code in codes:
                prov = 'CA' if code == 'TPS' else lieu['province']
                try:
                    row = taux_en_vigueur(desk, code, prov, jour)
                except Stop:
                    blo.append(MESSAGES['taxes56120_chevauchement'])
                    continue
                if not row:
                    blo.append('Aucun taux de %s inscrit pour %s à la date du %s dans la table des taux datés : un administrateur l’inscrit avec sa '
                               'source (Facturation › Réglages › Taux de taxes datés).' % (code, 'le Canada' if prov == 'CA' else _libelle_province(prov),
                                                                                         jour))
                    continue
                if row['statut'] != 'verifie':
                    avert.append('Taux de %s (%s %%) marqué « à revérifier » dans la table des taux datés.' % (code, row['taux'].replace('.', ',')))
                taxes.append({'code': code, 'libelle': LIBELLES_CODES[code], 'taux': row['taux'], 'base_cents': base,
                              'montant_cents': arrondi_cents(base, row['taux']), 'base': row['base'], 'taux_id': row['id'], 'statut': row['statut'],
                              'source': row['source_libelle'], 'source_url': row['source_url']})
                ids.append(row['id'])
            if 'TVQ' in codes:
                mentions.append('TVQ calculée sur le prix de vente hors TPS.')
    if lieu['province'] or lieu['detaxe']:
        avert.append(REGLE_A_REVERIFIER)
    if blo:
        taxes = []
    ctx_fige = {k: v for k, v in ctx.items() if k != 'inscriptions'}
    return {'lieu': {k: lieu[k] for k in ('province', 'regle', 'motif', 'detaxe')}, 'regime': list(regime.get('taxes') or ()),
            'taxes': taxes, 'total_cents': sum(t['montant_cents'] for t in taxes), 'base_taxable_cents': base, 'base_non_taxable_cents': hors_base,
            'mentions': mentions, 'bloquants': blo, 'avertissements': avert, 'taux_ids': ids, 'arrondi': ARRONDI, 'contexte': ctx_fige,
            'inscriptions': {k: v for k, v in ins.items() if v}}


def exigences(ttc_cents, taxes_percues=True):
    """Renseignements exigés sur la facture selon le total taxes comprises (Revenu Québec, page du 2026-07-20) : {'numeros', 'acheteur'}."""
    return {'numeros': bool(taxes_percues) and int(ttc_cents) >= SEUIL_NUMEROS_CENTS, 'acheteur': int(ttc_cents) >= SEUIL_ACHETEUR_CENTS}


def fiscal_de(resultat):
    """Profil fiscal d'un document (forme de ``fiscal5653.qualify``) à partir d'un ``calculer`` : régime ``taxes_ca``."""
    return {'regime': 'taxes_ca', 'regime_libelle': 'Taxes canadiennes (TPS, TVQ ou TVH selon le lieu de fourniture)', 'perimetre': 'ca',
            'categorie_tva': 'S', 'taux': None, 'mention': ' '.join(resultat['mentions']), 'fondement': resultat['lieu']['regle'],
            'source': SOURCE_RQ_CALCUL[0], 'tva_sur_debits': False, 'verifie_le': VERIFIE_LE, 'bloquants': list(resultat['bloquants']),
            'avertissements': list(resultat['avertissements']), 'taxes_ca': {k: v for k, v in resultat.items() if k not in ('bloquants', 'avertissements')}}


def ventilation(resultat):
    """Ventilation au format des totaux de ``facturation5653`` (une entrée par taxe)."""
    return [{'categorie': t['code'], 'code': t['code'], 'taux': t['taux'], 'base_ht_cents': t['base_cents'], 'tva_cents': t['montant_cents']}
            for t in resultat['taxes']]


# ------------------------------------------------------------------------------------------------ écrans (Facturation)
def _opt(valeurs, actuel, vide=None):
    out = '<option value="">%s</option>' % e(vide) if vide is not None else ''
    return out + ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == actuel else '', e(v)) for k, v in valeurs.items())


def _provinces():
    from .identites56120 import PROVINCES
    return {k: v[0] for k, v in PROVINCES.items()}


def formulaire_lieu(snap, montant):
    """Champ « Lieu de fourniture et taxes » de l'éditeur d'une facture canadienne (champs ``lieu_*`` de « Enregistrer et recalculer »)."""
    choix = snap.get('lieu_fourniture') or {}
    tc = (snap.get('fiscal') or {}).get('taxes_ca') or {}
    lieu = tc.get('lieu') or {}
    lignes = ''.join('<li>%s %s %% sur %s : <strong>%s</strong> <small class="b53-note">(%s ; %s)</small></li>' % (
        e(t['code']), e(t['taux'].replace('.', ',')), e(montant(t['base_cents'])), e(montant(t['montant_cents'])), e(STATUTS.get(t['statut'], t['statut'])),
        e(t['source'])) for t in tc.get('taxes') or [])
    resume = ('<div class="q120-taxes" data-q120-province="%s"><p><strong>Lieu de fourniture :</strong> <span data-q120-motif>%s</span></p>%s</div>') % (
        e(lieu.get('province') or '', quote=True), e(lieu.get('motif') or 'à déterminer (voir les questions ci-dessous)'),
        ('<ul class="b53-list">%s</ul>' % lignes) if lignes else '')
    prov = _provinces()
    return ('<fieldset class="q120-lieu"><legend>Lieu de fourniture et taxes canadiennes</legend>%s'
            '<label>Nature du service<select name="lieu_nature">%s</select></label>'
            '<label>Province de l’adresse du client (si elle manque à la fiche)<select name="lieu_province_client" data-c5670="sans">%s</select></label>'
            '<label>Province du tribunal (litige)<select name="lieu_province_tribunal" data-c5670="sans">%s</select></label>'
            '<label>Province de l’immeuble<select name="lieu_province_immeuble" data-c5670="sans">%s</select></label>'
            '<label>Client établi hors du Canada<select name="lieu_hors_canada">%s</select></label>'
            '<label>Fondement de la détaxation<input name="lieu_fondement_detaxe" maxlength="300" value="%s"></label>'
            '<label class="r52-day"><input type="checkbox" name="lieu_petit_fournisseur"%s> Petit fournisseur non inscrit : aucune taxe perçue</label>'
            '<label class="r52-day"><input type="checkbox" name="lieu_tvp_sans_objet"%s> Aucune taxe de vente provinciale distincte ne s’applique (BC, MB, SK)</label>'
            '<p class="b53-note">%s</p></fieldset>') % (
        resume, _opt(NATURES, choix.get('nature', ''), 'À choisir'), _opt(prov, choix.get('province_client', ''), 'Selon la fiche du client'),
        _opt(prov, choix.get('province_tribunal', ''), 'Selon le profil du dossier'), _opt(prov, choix.get('province_immeuble', ''), '—'),
        _opt(HORS_CANADA, choix.get('hors_canada', ''), '—'), e(choix.get('fondement_detaxe', ''), quote=True),
        ' checked' if choix.get('petit_fournisseur') else '', ' checked' if choix.get('tvp_sans_objet') else '', e(ARRONDI))


def choix_depuis_formulaire(data):
    """Champs ``lieu_*`` d'un formulaire → choix de la facture (valeurs contrôlées ; rien n'est déduit)."""
    out = {}
    if str(data.get('lieu_nature') or '') in NATURES:
        out['nature'] = str(data['lieu_nature'])
    for k in ('province_client', 'province_tribunal', 'province_immeuble'):
        v = _prov(data.get('lieu_' + k))
        if v:
            out[k] = v
    if str(data.get('lieu_hors_canada') or '') in HORS_CANADA:
        out['hors_canada'] = str(data['lieu_hors_canada'])
    f = re.sub(r'\s+', ' ', str(data.get('lieu_fondement_detaxe') or '')).strip()[:300]
    if f:
        out['fondement_detaxe'] = f
    for k in ('petit_fournisseur', 'tvp_sans_objet'):
        if data.get('lieu_' + k) in (True, 'true', 'on', '1'):
            out[k] = True
    return out


def section_taux_html(desk, role):
    """Facturation › Réglages : table des taux datés (lecture pour tous ; inscription par un administrateur)."""
    rows = ''.join('<tr%s><td>%s</td><td>%s</td><td>%s %%</td><td>%s</td><td>%s</td><td><a href="%s" rel="noopener noreferrer" target="_blank">%s</a></td>'
                   '<td>%s</td><td>%s</td></tr>' % (
                       ' class="q120-remplace"' if r['remplace_par'] else '', e(r['code']), e(r['province']), e(r['taux'].replace('.', ',')), e(r['date_debut']),
                       e(r['date_fin'] or '—'), e(r['source_url'], quote=True), e(r['source_libelle']), e(STATUTS.get(r['statut'], r['statut'])),
                       e(('remplacée par ' + r['remplace_par']) if r['remplace_par'] else (r['note'] or '')))
                   for r in taux(desk))
    form = ''
    if role == 'administrateur':
        form = ('<details><summary>Inscrire un taux daté (avec sa source)</summary><form class="m5-form b53-form" data-api="m5653/taxes/inscrire" data-reload>'
                '<input type="hidden" name="cle" value="%s"><label>Taxe<select name="code">%s</select></label>'
                '<label>Province (CA pour la TPS, QC pour la TVQ)<input name="province" maxlength="2" required></label>'
                '<label>Taux (%%)<input name="taux" inputmode="decimal" required></label><label>Date de début<input type="date" name="date_debut" required></label>'
                '<label>Date de fin (facultative)<input type="date" name="date_fin"></label><label>Source (libellé)<input name="source_libelle" maxlength="300" required></label>'
                '<label>Source (adresse https)<input name="source_url" maxlength="500" required></label><label>Statut<select name="statut">%s</select></label>'
                '<label>Ligne remplacée (identifiant, facultatif)<input name="remplace" maxlength="80"></label><label>Note<input name="note" maxlength="400"></label>'
                '<div class="b53-actions"><button class="ax-btn" type="submit">Inscrire le taux</button></div><p role="status" class="m5-status"></p></form></details>') % (
            secrets.token_hex(12), _opt(CODES, 'TVH'), _opt(STATUTS, 'a_reverifier'))
    return ('<section class="b53-section q120-taux" id="q120-taux"><h2>Taux de taxes datés</h2><p class="b53-note">Le calcul des taxes lit cette table '
            'à la date de la facture ; aucun taux n’est écrit dans le calcul. Une ligne n’est jamais modifiée : une correction la remplace. Aucun taux de '
            'TVH n’est inscrit d’office (aucune source vérifiée) : une fourniture en province harmonisée reste bloquée jusqu’à son inscription.</p>'
            '<div class="b53-table-wrap q120-defile"><table class="b53-table"><thead><tr><th scope="col">Taxe</th><th scope="col">Province</th><th scope="col">Taux</th>'
            '<th scope="col">Début</th><th scope="col">Fin</th><th scope="col">Source</th><th scope="col">Statut</th><th scope="col">Note</th></tr></thead>'
            '<tbody>%s</tbody></table></div>%s<p class="b53-note">%s</p></section>') % (rows, form, e(ARRONDI))


def message(code, detail=None):
    return MESSAGES.get(code, code)

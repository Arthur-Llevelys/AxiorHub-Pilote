"""5.6.120 (lot QC, cahier Québec § 6, § 13.4 et § 15.6) : relevé du fidéicommis — sommes reçues et versées, par client et par dossier, et export.

Décision de l'avocat (§ 13.4) : **relevé et export, pas une comptabilité complète.** Ce module :

- tient un **journal** chronologique par compte général en fidéicommis (art. 36 et 37 du Règlement sur la comptabilité et les normes
  d'exercice professionnel des avocats, RLRQ c B-1, r 5) avec les mentions de l'art. 38 — recettes : date, montant, payeur, client, dossier,
  objet, espèces ou non, solde ; débours : date, montant, bénéficiaire, client, dossier, objet, mode de retrait, numéro de chèque, solde —,
  le justificatif, et les **cartes-clients** (art. 39 : une fiche par client et dossier, solde courant) ;
- **sépare** les fonds des clients (ce relevé) des fonds du cabinet : une somme ne passe au cabinet que par un débours « transfert
  d'honoraires » rattaché à une facture émise, avec son justificatif ;
- **alerte** sur un retrait supérieur au solde connu du dossier (art. 56 à 60) : refusé sans confirmation expresse ; confirmé, il est inscrit
  avec l'alerte et le solde débiteur est signalé ; un transfert vers une facture au-delà du solde est toujours refusé. Autres alertes : recette
  en espèces de 7 500 $ ou plus (art. 69 à 71), retrait en espèces (art. 56 à 59), justificatif manquant ;
- **ne modifie jamais une écriture** : une erreur se corrige par une **contre-écriture** (sens inverse, même montant, motif, lien vers
  l'écriture corrigée) ; chaque écriture porte l'empreinte de la précédente du même compte (chaîne vérifiable : ``verifier_chaine``) ;
- **exporte** le journal au format CSV générique documenté (``FORMAT_EXPORT``) ; des formats propres à un logiciel comptable viendront ensuite ;
- **avance ≠ règlement** : une avance reçue n'est jamais un paiement de facture ; seul un transfert justifié vers une facture enregistre un
  règlement (``transferer_vers_facture`` → ``facturation5653.record_payment``, référence ``FIDEI-…``).

Ce qu'il ne fait PAS (``COUVERTURE``) : aucun mouvement d'argent, aucun paiement, aucune purge ; ni rapprochement bancaire, ni rapports
mensuels ou annuels au Barreau (art. 40 à 42 : logiciel comptable relié). Il n'est jamais présenté comme une comptabilité en fidéicommis
conforme. Réservé à un cabinet dont le droit applicable n'est pas le droit français (fonds des clients : fidéicommis ; en France : CARPA).
Les mentions et les articles cités sont repris de ``quebec-sources-2026-12-08.md`` (§ 6.1, [V]) ; le formulaire officiel du Barreau n'a pas
été lu ([NC]) : qualification à faire avec un professionnel québécois.
"""
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html import escape as e
import hashlib
import io
import json
import re
import secrets
from urllib.parse import quote

from .common import Stop, load_matters, matter_display

SCHEMA = '''CREATE TABLE IF NOT EXISTS fideicommis56120_comptes(id TEXT PRIMARY KEY, libelle TEXT NOT NULL, institution TEXT NOT NULL DEFAULT '',
  reference TEXT NOT NULL DEFAULT '', cree_par TEXT NOT NULL, cree_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS fideicommis56120_ecritures(id TEXT PRIMARY KEY, compte TEXT NOT NULL, numero INTEGER NOT NULL, sens TEXT NOT NULL,
  nature TEXT NOT NULL, jour TEXT NOT NULL, montant_cents INTEGER NOT NULL, matter TEXT NOT NULL, client TEXT NOT NULL DEFAULT '', tiers TEXT NOT NULL,
  objet TEXT NOT NULL, mode TEXT NOT NULL, especes INTEGER NOT NULL DEFAULT 0, numero_cheque TEXT NOT NULL DEFAULT '', justificatif TEXT NOT NULL DEFAULT '',
  facture TEXT NOT NULL DEFAULT '', corrige TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', alertes TEXT NOT NULL DEFAULT '[]',
  saisi_par TEXT NOT NULL, saisi_le TEXT NOT NULL, cle TEXT NOT NULL, precedente TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL,
  UNIQUE(compte, numero), UNIQUE(saisi_par, cle));
CREATE INDEX IF NOT EXISTS fideicommis56120_dossier ON fideicommis56120_ecritures(matter, compte, numero);'''
EXPORT = (('fideicommis', 'releve_du_fideicommis', 'fideicommis56120_ecritures', 'desk.sqlite3', 'matter'),
          ('fideicommis', 'comptes_en_fideicommis', 'fideicommis56120_comptes', 'desk.sqlite3', None))

COMPTE_DEFAUT = 'general'
SENS = {'recette': 'Recette', 'debours': 'Débours'}
NATURES = {'avance': ('recette', 'Avance reçue (honoraires et débours à venir)'), 'depot': ('recette', 'Somme reçue pour le compte du client'),
           'transfert_honoraires': ('debours', 'Transfert vers le cabinet, sur facture'), 'remboursement': ('debours', 'Remboursement au client'),
           'paiement_tiers': ('debours', 'Versement à un tiers pour le client'), 'contre_ecriture': ('', 'Contre-écriture (correction)')}
MODES = {'cheque': 'Chèque', 'virement': 'Virement', 'especes': 'Espèces', 'traite': 'Traite ou mandat', 'autre': 'Autre'}
SEUIL_ESPECES_CENTS = 750000           # 7 500 $ (art. 69 à 71)
ALERTES = {
    'retrait_superieur_au_solde': 'Retrait supérieur au solde connu du dossier (art. 56 à 59) : confirmé par l’auteur de l’écriture.',
    'solde_debiteur': 'Solde débiteur du dossier : à combler sans délai (art. 60).',
    'especes_7500': 'Recette en espèces de 7 500 $ ou plus : vérifiez l’exception applicable et la déclaration au directeur de l’inspection '
                    'professionnelle dans les 30 jours (art. 69 à 71).',
    'retrait_especes': 'Retrait en espèces : interdit sauf exception (art. 56 à 59 et 72) ; confirmé par l’auteur de l’écriture.',
    'justificatif_manquant': 'Justificatif à joindre (relevé, bordereau, avis de virement, copie du chèque).',
}
COUVERTURE_FAIT = ('Relevé des sommes reçues et versées, par client et par dossier (journal avec les mentions de l’art. 38 du règlement B-1, r 5, et '
                   'cartes-clients) ; contrôles (retrait supérieur au solde connu, solde débiteur, espèces, justificatifs) ; corrections par contre-écriture, '
                   'jamais de modification ; export CSV pour votre logiciel comptable.')
COUVERTURE_PAS = ('Aucun mouvement d’argent ni paiement : les virements et les chèques restent faits par vous. Ni rapprochement bancaire, ni rapport '
                  'mensuel ou annuel au Barreau : ils se font dans votre logiciel comptable relié. Ce relevé n’est pas, à lui seul, une comptabilité en '
                  'fidéicommis conforme ; sa qualification reste à faire avec un professionnel québécois.')
FORMAT_EXPORT = {
    'encodage': 'UTF-8 avec marque d’ordre des octets (BOM), pour une ouverture directe dans un tableur',
    'separateur': 'point-virgule (;)', 'fin_de_ligne': 'CRLF (RFC 4180)', 'guillemets': 'guillemets doubles autour d’un champ qui contient ; " ou un saut de ligne',
    'montants': 'en dollars, point décimal, deux décimales, sans séparateur de milliers (ex. 1234.50) ; recettes et débours dans deux colonnes',
    'dates': 'AAAA-MM-JJ',
    'colonnes': (('compte', 'Compte général en fidéicommis'), ('numero', 'Numéro chronologique de l’écriture dans le compte'), ('date', 'Date de l’écriture'),
                 ('sens', 'recette ou debours'), ('nature', 'Nature de l’écriture'), ('recette', 'Montant reçu'), ('debours', 'Montant versé'),
                 ('client', 'Client'), ('dossier', 'Dossier'), ('payeur_ou_beneficiaire', 'Payeur (recette) ou bénéficiaire (débours)'),
                 ('objet', 'Objet'), ('especes', 'oui si la somme est en espèces'), ('mode', 'Mode de réception ou de retrait'),
                 ('numero_cheque', 'Numéro du chèque'), ('justificatif', 'Référence du justificatif'), ('facture', 'Facture visée (transfert d’honoraires)'),
                 ('corrige_ecriture', 'Numéro de l’écriture corrigée (contre-écriture)'), ('motif_correction', 'Motif de la correction'),
                 ('solde_dossier_apres', 'Solde du dossier après l’écriture'), ('solde_compte_apres', 'Solde du compte après l’écriture'),
                 ('alertes', 'Alertes'), ('saisi_par', 'Auteur de l’écriture'), ('saisi_le', 'Date et heure de saisie (UTC)'),
                 ('empreinte', 'Empreinte SHA-256 chaînée de l’écriture')),
}
MESSAGES = {
    'fidei56120_reserve_quebec': 'Le relevé du fidéicommis est réservé à un cabinet de droit québécois (en France, les fonds des clients passent par la CARPA).',
    'fidei56120_nature_invalide': 'Nature d’écriture inconnue.',
    'fidei56120_montant_invalide': 'Montant invalide : un nombre positif, au cent près.',
    'fidei56120_date_invalide': 'Date invalide : format AAAA-MM-JJ, jamais dans le futur (l’écriture se fait dès la réception ou le retrait).',
    'fidei56120_mentions_requises': 'Mentions obligatoires manquantes : payeur ou bénéficiaire, objet et mode (art. 38).',
    'fidei56120_cheque_requis': 'Numéro du chèque obligatoire pour un retrait ou une recette par chèque.',
    'fidei56120_retrait_superieur_au_solde': 'Retrait supérieur au solde disponible du dossier dans le compte choisi ({solde}) : rien n’a été inscrit. Vérifiez le montant ; si le retrait a '
                                             'réellement eu lieu, confirmez-le expressément (le solde débiteur sera signalé).',
    'fidei56120_retrait_especes': 'Retrait en espèces : interdit sauf exception (art. 56 à 59 et 72). Rien n’a été inscrit ; confirmez-le expressément s’il a eu lieu.',
    'fidei56120_transfert_superieur_au_solde': 'Transfert supérieur au solde disponible du dossier dans le compte choisi ({solde}) : refusé, rien n’a été inscrit.',
    'fidei56120_transfert_superieur_au_du': 'Transfert supérieur au reste dû de la facture ({du}), transferts déjà inscrits et pas encore appliqués déduits : '
                                            'refusé, rien n’a été inscrit.',
    'fidei56120_facture_requise': 'Choisissez une facture émise et non soldée du dossier.',
    'fidei56120_justificatif_requis': 'Un transfert vers une facture exige son justificatif (avis de virement, copie du chèque) : rien n’a été inscrit.',
    'fidei56120_ecriture_absente': 'Écriture introuvable, ou dossier non accessible avec vos droits.',
    'fidei56120_deja_corrigee': 'Cette écriture a déjà été corrigée par une contre-écriture.',
    'fidei56120_contre_ecriture_non_corrigeable': 'Une contre-écriture ne se corrige pas : inscrivez une nouvelle écriture.',
    'fidei56120_transfert_applique': 'Ce transfert a payé une facture : corrigez d’abord le règlement de la facture avec votre comptable ; la contre-écriture '
                                     'n’est pas faite ici.',
    'fidei56120_motif_requis': 'Indiquez le motif de la correction.',
    'fidei56120_compte_inconnu': 'Compte en fidéicommis inconnu.',
    'fidei56120_libelle_requis': 'Indiquez le libellé du compte.',
    'fidei56120_cle_requise': 'Demande incomplète : rechargez la page.',
    'fidei56120_cle_deja_utilisee': 'Cette demande a déjà servi avec un autre contenu : rechargez la page. Rien n’a été inscrit.',
    'fidei56120_role_insuffisant': 'Votre compte n’a pas le droit « facturation » : rien n’est fait.',
}

_PRETS = set()


def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


class Refus(Stop):
    """Refus avec des valeurs à insérer dans le message (``detail``)."""

    def __init__(self, code, **detail):
        super().__init__(code)
        self.detail = detail


def message(code, detail=None):
    texte = MESSAGES.get(code, code)
    try:
        return texte.format(**(detail or {}))
    except (KeyError, IndexError, ValueError):
        return texte


def actif(desk):
    """Relevé disponible : cabinet dont le droit applicable n'est pas le droit français (fonds des clients : fidéicommis)."""
    try:
        from .juridiction56120 import droit_cabinet, profil_du_droit
        return profil_du_droit(droit_cabinet(desk)).get('fonds_clients') == 'fidéicommis'
    except Exception:   # noqa: BLE001
        return False


def _exiger(desk, acteur, role):
    if not actif(desk):
        raise Stop('fidei56120_reserve_quebec')
    from .facturation5653 import _require
    try:
        _require(desk, acteur, role, 'facturation')
    except Stop as ex:
        if str(ex).split(':')[0] == 'role_insuffisant':
            raise Stop('fidei56120_role_insuffisant') from None
        raise
    ensure_schema(desk)


def _dossier(desk, mid):
    from .facturation5653 import _matter
    try:
        return _matter(desk, str(mid or ''))
    except Stop:
        raise Stop('fidei56120_ecriture_absente') from None


def _montant(desk, cents):
    from .profil56120 import montant
    return montant(desk, cents)


def _cents(v):
    s = re.sub(r'[\s  $]|CAD', '', str(v or ''))
    if re.fullmatch(r'\d{1,3}(,\d{3})+(\.\d{1,2})?', s):
        s = s.replace(',', '')
    elif re.fullmatch(r'\d+,\d{1,2}', s):
        s = s.replace(',', '.')
    if not re.fullmatch(r'\d+(\.\d{1,2})?', s):
        raise Stop('fidei56120_montant_invalide')
    try:
        c = int((Decimal(s) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise Stop('fidei56120_montant_invalide') from None
    if c <= 0 or c > 10 ** 12:
        raise Stop('fidei56120_montant_invalide')
    return c


def _jour(desk, v):
    t = str(v or '').strip()[:10]
    try:
        j = date.fromisoformat(t)
    except ValueError:
        raise Stop('fidei56120_date_invalide') from None
    from .facturation5653 import _today
    if j > _today(desk):
        raise Stop('fidei56120_date_invalide')
    return j.isoformat()


def _texte(v, maxi=200):
    return re.sub(r'\s+', ' ', str(v or '')).strip()[:maxi]


# ------------------------------------------------------------------------------------------------ comptes
def comptes(desk):
    ensure_schema(desk)
    rows = [dict(r) for r in desk.db.execute('SELECT * FROM fideicommis56120_comptes ORDER BY cree_le')]
    if not any(r['id'] == COMPTE_DEFAUT for r in rows):
        rows.insert(0, {'id': COMPTE_DEFAUT, 'libelle': 'Compte général en fidéicommis', 'institution': '', 'reference': '', 'cree_par': '', 'cree_le': ''})
    return rows


def ajouter_compte(desk, acteur, role, data):
    """Nouveau compte général (art. 36 : livres distincts par compte) ; administrateur. Aucune suppression."""
    _exiger(desk, acteur, role)
    if role != 'administrateur':
        raise Stop('fidei56120_role_insuffisant')
    lib = _texte(data.get('libelle'), 120)
    if not lib:
        raise Stop('fidei56120_libelle_requis')
    ref = _texte(data.get('reference'), 40)
    ref = ('•••' + ref[-4:]) if len(ref) > 4 else ref           # jamais le numéro de compte complet
    ident = 'c-' + secrets.token_hex(5)
    desk.db.execute('INSERT INTO fideicommis56120_comptes(id,libelle,institution,reference,cree_par,cree_le) VALUES(?,?,?,?,?,?)',
                    (ident, lib, _texte(data.get('institution'), 120), ref, str(acteur or '')[:120], _maintenant()))
    desk.db.commit()
    desk.audit('fideicommis56120_compte', {'compte': ident, 'owner': acteur})
    return {'compte': ident, 'message': 'Compte ajouté.'}


def _compte(desk, cid):
    cid = str(cid or COMPTE_DEFAUT)
    if not any(c['id'] == cid for c in comptes(desk)):
        raise Stop('fidei56120_compte_inconnu')
    return cid


# ------------------------------------------------------------------------------------------------ soldes
def solde_dossier(desk, mid, compte=None):
    """Solde connu (cents) des fonds détenus pour le dossier (tous comptes, ou un compte) : recettes moins débours inscrits."""
    ensure_schema(desk)
    return _solde_brut(desk, mid, compte)


def _solde_brut(desk, mid, compte=None):
    """Même calcul, sans préparation du schéma (aucune validation) : utilisable sous le verrou d'une inscription."""
    sql = "SELECT COALESCE(SUM(CASE WHEN sens='recette' THEN montant_cents ELSE -montant_cents END),0) FROM fideicommis56120_ecritures WHERE matter=?"
    args = [str(mid)]
    if compte:
        sql += ' AND compte=?'
        args.append(str(compte))
    return int(desk.db.execute(sql, args).fetchone()[0])


def _solde_compte(desk, compte):
    return int(desk.db.execute("SELECT COALESCE(SUM(CASE WHEN sens='recette' THEN montant_cents ELSE -montant_cents END),0) FROM fideicommis56120_ecritures "
                               "WHERE compte=?", (compte,)).fetchone()[0])


# ------------------------------------------------------------------------------------------------ inscription
_CHAMPS_EMPREINTE = ('id', 'compte', 'numero', 'sens', 'nature', 'jour', 'montant_cents', 'matter', 'client', 'tiers', 'objet', 'mode', 'especes',
                     'numero_cheque', 'justificatif', 'facture', 'corrige', 'motif', 'alertes', 'saisi_par', 'saisi_le', 'precedente')


def _empreinte(ligne):
    return hashlib.sha256(json.dumps({k: ligne[k] for k in _CHAMPS_EMPREINTE}, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _client_du_dossier(desk, mid, m):
    try:
        from .facturation5653 import client
        nom = client(desk, mid).get('nom')
    except Exception:   # noqa: BLE001
        nom = ''
    return _texte(nom or m.get('client_name') or '', 160)


def _inscrire(desk, acteur, ligne, cle, contenu_cle, controler=None):
    """Insertion sous verrou : numéro chronologique du compte, empreinte chaînée ; idempotence par (auteur, clé).

    5.6.121 (audit 5.6.120, B120-02 et B120-03) : sous ``BEGIN IMMEDIATE``, le reçu de la même demande (même auteur, même clé, même
    contenu) est cherché D'ABORD et rendu tel quel (aucune seconde écriture, aucun nouveau contrôle de solde) ; sinon ``controler(ligne)``
    refait les contrôles variables (soldes, reste dû) et fixe les alertes, puis la ligne est insérée dans la même transaction."""
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', str(cle or '')):
        raise Stop('fidei56120_cle_requise')
    from .pause5629 import checkpoint
    checkpoint(desk)
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        # Le reçu antérieur prime sur les soldes actuels, qui ont changé du fait du premier clic.
        # La lecture sous verrou évite aussi deux insertions simultanées pour la même clé.
        ancien = desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE saisi_par=? AND cle=?', (str(acteur or ''), cle)).fetchone()
        if ancien:
            a = dict(ancien)
            if not all(str(a.get(k)) == str(v) for k, v in contenu_cle.items()):
                raise Stop('fidei56120_cle_deja_utilisee')
            desk.db.commit()
            return a
        if controler is not None:
            controler(ligne)
        der = desk.db.execute('SELECT numero, empreinte FROM fideicommis56120_ecritures WHERE compte=? ORDER BY numero DESC LIMIT 1',
                              (ligne['compte'],)).fetchone()
        ligne = {**ligne, 'id': 'fid-' + secrets.token_hex(8), 'numero': (der['numero'] + 1) if der else 1, 'precedente': der['empreinte'] if der else '',
                 'saisi_par': str(acteur or '')[:120], 'saisi_le': _maintenant(), 'cle': cle}
        ligne['empreinte'] = _empreinte(ligne)
        cols = list(_CHAMPS_EMPREINTE) + ['cle', 'empreinte']
        desk.db.execute('INSERT INTO fideicommis56120_ecritures(%s) VALUES(%s)' % (','.join(cols), ','.join('?' * len(cols))), [ligne[c] for c in cols])
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.audit('fideicommis56120_ecriture', {'compte': ligne['compte'], 'numero': ligne['numero'], 'sens': ligne['sens'], 'nature': ligne['nature'],
                                            'matter': ligne['matter'], 'alertes': json.loads(ligne['alertes']), 'owner': acteur})
    return ligne


def inscrire(desk, acteur, role, data):
    """Inscrit une recette ou un débours (relevé : aucune somme n'est déplacée). ``data`` : dossier, nature, jour, montant, tiers (payeur ou
    bénéficiaire), objet, mode, numero_cheque, justificatif, compte, ``confirme_depassement`` (retrait au-delà du solde connu ou en espèces),
    ``cle`` (idempotence). Retour : l'écriture et ses alertes."""
    _exiger(desk, acteur, role)
    nature = str(data.get('nature') or '')
    if nature not in NATURES or nature in ('contre_ecriture', 'transfert_honoraires'):
        raise Stop('fidei56120_nature_invalide')
    return _ecriture(desk, acteur, data, nature)


def _ecriture(desk, acteur, data, nature, facture='', exiger_justificatif=False):
    sens = NATURES[nature][0]
    mid = str(data.get('dossier') or '')
    m = _dossier(desk, mid)
    compte = _compte(desk, data.get('compte'))
    montant = _cents(data.get('montant'))
    jour = _jour(desk, data.get('jour'))
    tiers, objet, mode = _texte(data.get('tiers'), 200), _texte(data.get('objet'), 300), str(data.get('mode') or '')
    if not tiers or not objet or mode not in MODES:
        raise Stop('fidei56120_mentions_requises')
    cheque = _texte(data.get('numero_cheque'), 40)
    if mode == 'cheque' and not cheque:
        raise Stop('fidei56120_cheque_requis')
    justificatif = _texte(data.get('justificatif'), 300)
    if exiger_justificatif and not justificatif:
        raise Stop('fidei56120_justificatif_requis')
    confirme = data.get('confirme_depassement') in (True, 'true', 'on', '1', 1)
    if sens == 'debours' and mode == 'especes' and not confirme:   # règle fixe : contrôlée avant le verrou, comme avant
        raise Stop('fidei56120_retrait_especes')
    ligne = {'compte': compte, 'sens': sens, 'nature': nature, 'jour': jour, 'montant_cents': montant, 'matter': mid, 'client': _client_du_dossier(desk, mid, m),
             'tiers': tiers, 'objet': objet, 'mode': mode, 'especes': int(mode == 'especes'), 'numero_cheque': cheque, 'justificatif': justificatif,
             'facture': facture, 'corrige': '', 'motif': '', 'alertes': '[]'}
    contenu = {k: ligne[k] for k in ('compte', 'nature', 'jour', 'montant_cents', 'matter', 'tiers', 'objet', 'mode', 'numero_cheque', 'facture')}

    def controler(ligne):
        """5.6.121 (audit 5.6.120, B120-02) : appelé par ``_inscrire`` SOUS ``BEGIN IMMEDIATE``, après la recherche du reçu (B120-03) et avant
        l'insertion : aucune autre connexion ne peut inscrire une dépense entre ce contrôle et l'écriture. Le disponible est celui du dossier
        DANS le compte effectivement débité (et jamais plus que celui du dossier tous comptes confondus) ; pour une facture, les transferts
        inscrits mais pas encore appliqués (ni contre-passés) réservent leur montant. Lectures brutes : rien n'est validé pendant le contrôle."""
        alertes = []
        if facture:
            du = _reste_affectable(desk, facture)
            if montant > du:
                raise Refus('fidei56120_transfert_superieur_au_du', du=_montant(desk, max(du, 0)))
        if sens == 'debours':
            solde = min(_solde_brut(desk, mid), _solde_brut(desk, mid, compte))
            if mode == 'especes':
                alertes.append('retrait_especes')
            if montant > solde:
                if facture:   # un transfert ne se confirme jamais au-delà des fonds du dossier
                    raise Refus('fidei56120_transfert_superieur_au_solde', solde=_montant(desk, solde))
                if not confirme:
                    raise Refus('fidei56120_retrait_superieur_au_solde', solde=_montant(desk, solde))
                alertes.append('retrait_superieur_au_solde')
            if solde - montant < 0:
                alertes.append('solde_debiteur')
        elif mode == 'especes' and montant >= SEUIL_ESPECES_CENTS:
            alertes.append('especes_7500')
        if not justificatif:
            alertes.append('justificatif_manquant')
        ligne['alertes'] = json.dumps(alertes, ensure_ascii=False)

    out = _inscrire(desk, acteur, ligne, str(data.get('cle') or ''), contenu, controler=controler)
    return _vue_ecriture(desk, out)


def contre_ecriture(desk, acteur, role, data):
    """Corrige une écriture par une contre-écriture : sens inverse, même montant, même dossier et même compte, motif obligatoire ; l'écriture
    d'origine n'est jamais modifiée (elle apparaît « corrigée par n° … »)."""
    _exiger(desk, acteur, role)
    ident = str(data.get('ecriture') or '')
    row = desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE id=?', (ident,)).fetchone()
    if not row:
        raise Stop('fidei56120_ecriture_absente')
    src = dict(row)
    _dossier(desk, src['matter'])
    if src['nature'] == 'contre_ecriture':
        raise Stop('fidei56120_contre_ecriture_non_corrigeable')
    motif = _texte(data.get('motif'), 300)
    if not motif:
        raise Stop('fidei56120_motif_requis')
    sens = 'debours' if src['sens'] == 'recette' else 'recette'
    from .facturation5653 import _today
    ligne = {'compte': src['compte'], 'sens': sens, 'nature': 'contre_ecriture', 'jour': _today(desk).isoformat(), 'montant_cents': src['montant_cents'],
             'matter': src['matter'], 'client': src['client'], 'tiers': src['tiers'], 'objet': 'Correction de l’écriture n° %d : %s' % (src['numero'], src['objet']),
             'mode': src['mode'], 'especes': src['especes'], 'numero_cheque': src['numero_cheque'], 'justificatif': src['justificatif'], 'facture': src['facture'],
             'corrige': ident, 'motif': motif, 'alertes': '[]'}

    def controler(ligne):
        """5.6.121 (B120-02, B120-03) : sous le verrou, après la recherche du reçu : une seule contre-écriture par écriture, jamais sur un transfert
        déjà appliqué à sa facture ; alerte de solde relue."""
        if desk.db.execute('SELECT 1 FROM fideicommis56120_ecritures WHERE corrige=?', (ident,)).fetchone():
            raise Stop('fidei56120_deja_corrigee')
        if src['nature'] == 'transfert_honoraires' and _paiement_de(desk, src):
            raise Stop('fidei56120_transfert_applique')
        alertes = []
        if sens == 'debours' and _solde_brut(desk, src['matter']) - src['montant_cents'] < 0:
            alertes.append('solde_debiteur')
        ligne['alertes'] = json.dumps(alertes, ensure_ascii=False)

    out = _inscrire(desk, acteur, ligne, str(data.get('cle') or ''), {'corrige': ident, 'motif': motif}, controler=controler)
    return _vue_ecriture(desk, out)


# ------------------------------------------------------------------------------------------------ transfert vers une facture (avance ≠ règlement)
def _reference(ecriture):
    return 'FIDEI-%s-%d' % (ecriture['compte'], ecriture['numero'])


def _paiement_de(desk, ecriture):
    if not ecriture.get('facture'):
        return None
    return desk.db.execute('SELECT * FROM b53_payments WHERE document=? AND upper(trim(reference))=?',
                           (ecriture['facture'], _reference(ecriture).upper())).fetchone()


def _reste_affectable(desk, facture):
    """5.6.121 (B120-02) : reste dû de la facture moins les transferts déjà inscrits vers elle, pas encore appliqués à son règlement et non
    contre-passés : la même créance ne peut pas être affectée deux fois. Lectures brutes (utilisable sous le verrou)."""
    from . import facturation5653 as Fa
    reserves = desk.db.execute("SELECT f.* FROM fideicommis56120_ecritures f WHERE f.nature='transfert_honoraires' AND f.facture=? "
                               "AND NOT EXISTS(SELECT 1 FROM fideicommis56120_ecritures c WHERE c.corrige=f.id)", (str(facture),)).fetchall()
    attente = sum(int(r['montant_cents']) for r in reserves if not _paiement_de(desk, dict(r)))
    return Fa.invoice_balance(desk, facture) - attente


def factures_payables(desk, mid):
    """Factures émises du dossier encore dues (reste dû > 0), pour le transfert."""
    from . import facturation5653 as F
    out = []
    for d in F.documents(desk, mid, kinds=('facture',), limit=None):
        if d['number'] and d['state'] not in ('abandonne',):
            du = F.invoice_balance(desk, d['id'])
            if du > 0:
                out.append({'id': d['id'], 'numero': d['number'], 'du_cents': du})
    return out


def transferer_vers_facture(desk, acteur, role, data):
    """Transfert justifié des fonds du dossier vers le cabinet, en paiement d'une facture émise : débours « transfert d'honoraires » inscrit
    au relevé, puis règlement de la facture (``facturation5653.record_payment``, moyen « fidéicommis », référence ``FIDEI-<compte>-<n°>``).
    Seul chemin par lequel une somme reçue en fidéicommis paie une facture. Refusé au-delà du solde du dossier ou du reste dû."""
    _exiger(desk, acteur, role)
    from . import facturation5653 as F
    fid = str(data.get('facture') or '')
    try:
        doc = F.get(desk, fid)
    except Stop:
        raise Stop('fidei56120_facture_requise') from None
    if doc['kind'] != 'facture' or not doc['number']:
        raise Stop('fidei56120_facture_requise')
    mid = doc['matter']
    montant = _cents(data.get('montant'))
    cle = str(data.get('cle') or '')
    deja = desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE saisi_par=? AND cle=?', (str(acteur or ''), cle)).fetchone()
    if not deja:   # premier avis lisible ; les mêmes contrôles sont refaits sous le verrou de l'inscription (B120-02)
        du = _reste_affectable(desk, fid)
        if montant > du:
            raise Refus('fidei56120_transfert_superieur_au_du', du=_montant(desk, max(du, 0)))
        solde = min(solde_dossier(desk, mid), solde_dossier(desk, mid, _compte(desk, data.get('compte'))))
        if montant > solde:
            raise Refus('fidei56120_transfert_superieur_au_solde', solde=_montant(desk, solde))
    from .facturation5653 import entity
    tiers = _texte((entity(desk).get('identite') or {}).get('nom') or 'Cabinet', 160) + ' (compte d’administration)'
    vue = _ecriture(desk, acteur, {**data, 'dossier': mid, 'tiers': tiers, 'objet': 'Honoraires — facture %s' % doc['number'],
                                   'mode': data.get('mode') or 'virement', 'confirme_depassement': False}, 'transfert_honoraires', facture=fid,
                    exiger_justificatif=True)
    return appliquer(desk, acteur, role, {'ecriture': vue['id']}, vue)


def appliquer(desk, acteur, role, data, vue=None):
    """Enregistre (ou reprend, idempotent) le règlement de la facture correspondant à un transfert déjà inscrit."""
    _exiger(desk, acteur, role)
    row = desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE id=?', (str(data.get('ecriture') or ''),)).fetchone()
    if not row or row['nature'] != 'transfert_honoraires':
        raise Stop('fidei56120_ecriture_absente')
    src = dict(row)
    _dossier(desk, src['matter'])
    from . import facturation5653 as F
    if not _paiement_de(desk, src):
        F.record_payment(desk, acteur, role, src['facture'], str(Decimal(src['montant_cents']) / 100), src['jour'], 'fidéicommis', _reference(src))
    out = vue or _vue_ecriture(desk, src)
    out['facture'] = F.get(desk, src['facture'])['number']
    out['applique'] = True
    out['message'] = 'Transfert inscrit au relevé et appliqué à la facture %s (règlement « fidéicommis »).' % out['facture']
    return out


# ------------------------------------------------------------------------------------------------ lecture
def _vue_ecriture(desk, r, solde_dossier_apres=None, solde_compte_apres=None):
    alertes = json.loads(r.get('alertes') or '[]')
    return {'id': r['id'], 'compte': r['compte'], 'numero': r['numero'], 'sens': r['sens'], 'sens_libelle': SENS.get(r['sens'], r['sens']),
            'nature': r['nature'], 'nature_libelle': NATURES.get(r['nature'], ('', r['nature']))[1], 'jour': r['jour'], 'montant_cents': r['montant_cents'],
            'matter': r['matter'], 'client': r['client'], 'tiers': r['tiers'], 'objet': r['objet'], 'mode': r['mode'], 'mode_libelle': MODES.get(r['mode'], r['mode']),
            'especes': bool(r['especes']), 'numero_cheque': r['numero_cheque'], 'justificatif': r['justificatif'], 'facture': r['facture'], 'corrige': r['corrige'],
            'motif': r['motif'], 'alertes': alertes, 'alertes_libelles': [ALERTES.get(a, a) for a in alertes], 'saisi_par': r['saisi_par'],
            'saisi_le': r['saisi_le'], 'empreinte': r['empreinte'], 'solde_dossier_apres': solde_dossier_apres, 'solde_compte_apres': solde_compte_apres,
            'message': 'Écriture n° %d inscrite au relevé.' % r['numero']}


def _visibles(desk):
    from .membres5650 import viewer_hidden
    return viewer_hidden() or frozenset()


def journal(desk, compte=None, debut='', fin='', matter=''):
    """Journal chronologique (art. 38) avec le solde du dossier et du compte après chaque écriture ; dossiers réservés écartés (``partiel``)."""
    ensure_schema(desk)
    cache = {}
    caches = _visibles(desk)
    corrigees = {r[0]: r[1] for r in desk.db.execute("SELECT corrige, numero FROM fideicommis56120_ecritures WHERE corrige<>''")}
    out, partiel = [], False
    soldes_d, soldes_c = {}, {}
    for r in desk.db.execute('SELECT * FROM fideicommis56120_ecritures ORDER BY compte, numero'):
        r = dict(r)
        signe = r['montant_cents'] if r['sens'] == 'recette' else -r['montant_cents']
        soldes_d[r['matter']] = soldes_d.get(r['matter'], 0) + signe
        soldes_c[r['compte']] = soldes_c.get(r['compte'], 0) + signe
        if compte and r['compte'] != compte:
            continue
        if (debut and r['jour'] < debut) or (fin and r['jour'] > fin) or (matter and r['matter'] != str(matter)):
            continue
        if r['matter'] in caches:
            partiel = True
            continue
        v = _vue_ecriture(desk, r, soldes_d[r['matter']], soldes_c[r['compte']])
        v['corrigee_par'] = corrigees.get(r['id'])
        if r['nature'] == 'transfert_honoraires':
            v['applique'] = bool(_paiement_de(desk, r))
        if r['matter'] not in cache:
            try:
                cache[r['matter']] = matter_display(next(m for m in load_matters(desk.c) if str(m['id']) == r['matter']))
            except StopIteration:
                cache[r['matter']] = r['matter']
        v['dossier'] = cache[r['matter']]
        out.append(v)
    return {'ecritures': out, 'partiel': partiel}


def soldes(desk):
    """Cartes-clients résumées : par dossier, recettes, débours, solde, alertes ; total des fonds détenus pour les clients."""
    ensure_schema(desk)
    caches = _visibles(desk)
    noms = {str(m['id']): (matter_display(m), str(m.get('client_name') or '')) for m in load_matters(desk.c)}
    out, partiel = [], False
    for r in desk.db.execute("SELECT matter, MAX(client) AS client, SUM(CASE WHEN sens='recette' THEN montant_cents ELSE 0 END) AS recettes, "
                             "SUM(CASE WHEN sens='debours' THEN montant_cents ELSE 0 END) AS debours, COUNT(*) AS n FROM fideicommis56120_ecritures "
                             "GROUP BY matter ORDER BY matter"):
        if r['matter'] in caches:
            partiel = True
            continue
        alertes = set()
        for (a,) in desk.db.execute('SELECT alertes FROM fideicommis56120_ecritures WHERE matter=?', (r['matter'],)):
            alertes.update(json.loads(a or '[]'))
        solde = int(r['recettes'] or 0) - int(r['debours'] or 0)
        if solde < 0:
            alertes.add('solde_debiteur')
        else:
            alertes.discard('solde_debiteur')
        out.append({'matter': r['matter'], 'dossier': noms.get(r['matter'], (r['matter'], ''))[0], 'client': r['client'] or noms.get(r['matter'], ('', ''))[1],
                    'recettes_cents': int(r['recettes'] or 0), 'debours_cents': int(r['debours'] or 0), 'solde_cents': solde, 'ecritures': r['n'],
                    'alertes': sorted(alertes)})
    return {'dossiers': out, 'total_cents': sum(x['solde_cents'] for x in out), 'partiel': partiel}


def carte_client(desk, mid):
    """Carte-client (art. 39) : écritures du dossier, tous comptes, avec le solde courant."""
    _dossier(desk, mid)
    return journal(desk, matter=str(mid))


def verifier_chaine(desk, compte=COMPTE_DEFAUT):
    """Rejoue la chaîne d'empreintes d'un compte : {'ok', 'ecritures', 'rupture'} — une écriture modifiée hors d'AxiorHub est détectée."""
    ensure_schema(desk)
    prec, n = '', 0
    for r in desk.db.execute('SELECT * FROM fideicommis56120_ecritures WHERE compte=? ORDER BY numero', (compte,)):
        r = dict(r)
        n += 1
        if r['precedente'] != prec or _empreinte(r) != r['empreinte'] or r['numero'] != n:
            return {'ok': False, 'ecritures': n, 'rupture': r['numero']}
        prec = r['empreinte']
    return {'ok': True, 'ecritures': n, 'rupture': None}


# ------------------------------------------------------------------------------------------------ export CSV générique
def _dollars(cents):
    return '%d.%02d' % divmod(int(cents), 100) if cents >= 0 else '-%d.%02d' % divmod(-int(cents), 100)


def _cellule(v):
    t = str(v if v is not None else '')
    return ("'" + t) if t[:1] in ('=', '+', '-', '@', '\t', '\r') else t    # aucune formule interprétée par un tableur


def export_csv(desk, acteur, role, compte=None, debut='', fin=''):
    """Journal au format CSV générique (``FORMAT_EXPORT``) : (octets, nom de fichier, partiel). Lecture seule."""
    _exiger(desk, acteur, role)
    compte = _compte(desk, compte) if compte else None
    j = journal(desk, compte, debut, fin)
    numeros = {}
    for (i, n) in desk.db.execute('SELECT id, numero FROM fideicommis56120_ecritures'):
        numeros[i] = n
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';', quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator='\r\n')
    w.writerow([c for c, _ in FORMAT_EXPORT['colonnes']])
    for v in j['ecritures']:
        w.writerow([_cellule(x) for x in (
            v['compte'], v['numero'], v['jour'], v['sens'], v['nature'], _dollars(v['montant_cents']) if v['sens'] == 'recette' else '',
            _dollars(v['montant_cents']) if v['sens'] == 'debours' else '', v['client'], v['matter'], v['tiers'], v['objet'], 'oui' if v['especes'] else 'non',
            v['mode'], v['numero_cheque'], v['justificatif'], v['facture'], numeros.get(v['corrige'], ''), v['motif'])] +
            [_dollars(v['solde_dossier_apres']), _dollars(v['solde_compte_apres'])] +
            [_cellule(x) for x in (' | '.join(v['alertes']), v['saisi_par'], v['saisi_le'], v['empreinte'])])
    nom = 'releve-fideicommis-%s%s%s.csv' % (compte or 'tous-comptes', ('-du-' + debut) if debut else '', ('-au-' + fin) if fin else '')
    if j['partiel']:
        nom = nom.replace('.csv', '-partiel.csv')
    desk.audit('fideicommis56120_export', {'compte': compte or '', 'lignes': len(j['ecritures']), 'partiel': j['partiel'], 'owner': acteur})
    return ('﻿' + buf.getvalue()).encode('utf-8'), nom, j['partiel']


# ------------------------------------------------------------------------------------------------ écran (Facturation › Fidéicommis)
def _opt(valeurs, actuel='', vide=None):
    out = '<option value="">%s</option>' % e(vide) if vide is not None else ''
    return out + ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == actuel else '', e(v)) for k, v in valeurs.items())


def couverture_html():
    return ('<aside class="b55-setup q120-couverture" role="note" aria-labelledby="q120-couv-t" data-q120-couverture><h2 id="q120-couv-t">Ce que fait ce relevé, et ce '
            'qu’il ne fait pas</h2><div class="q120-couv-grille"><div><h3>AxiorHub fait</h3><p>%s</p></div><div><h3>AxiorHub ne fait pas</h3><p>%s</p></div>'
            '</div></aside>') % (e(COUVERTURE_FAIT), e(COUVERTURE_PAS))


def page_html(desk, prefix, acteur, role, args, form, hidden, money, matter_options):
    """Vue « Fidéicommis » de la page Facturation. ``form``, ``hidden``, ``money``, ``matter_options`` : aides de ``web5653``."""
    if not actif(desk):
        return '<p class="b53-note">%s</p></div>' % e(MESSAGES['fidei56120_reserve_quebec'])
    ensure_schema(desk)
    from .facturation5653 import _today
    aujourdhui = _today(desk).isoformat()
    s = soldes(desk)
    lignes_s = ''.join('<tr data-q120-dossier="%s"><td>%s</td><td>%s</td><td class="num">%s</td><td class="num">%s</td><td class="num%s">%s</td><td>%s</td>'
                       '<td><a href="?%s">Carte-client</a></td></tr>' % (
                           e(x['matter'], quote=True), e(x['dossier']), e(x['client']), e(money(x['recettes_cents'])), e(money(x['debours_cents'])),
                           ' ko' if x['solde_cents'] < 0 else '', e(money(x['solde_cents'])), e(' ; '.join(ALERTES.get(a, a) for a in x['alertes']) or '—'),
                           e('vue=fideicommis&carte=' + quote(x['matter'], safe=''), quote=True)) for x in s['dossiers'])
    cpt = {c['id']: c['libelle'] for c in comptes(desk)}
    inscrire_f = form('fideicommis/inscrire', '<input type="hidden" name="cle" value="%s">' % secrets.token_hex(12) + (
        '<label>Dossier<select name="dossier" required data-c5670="sans">%s</select></label><label>Compte<select name="compte">%s</select></label>'
        '<label>Nature<select name="nature" required>%s</select></label><label>Date<input type="date" name="jour" value="%s" max="%s" required></label>'
        '<label>Montant<input name="montant" inputmode="decimal" required></label><label>Payeur ou bénéficiaire<input name="tiers" maxlength="200" required></label>'
        '<label>Objet<input name="objet" maxlength="300" required></label><label>Mode<select name="mode" required>%s</select></label>'
        '<label>N° du chèque<input name="numero_cheque" maxlength="40"></label><label>Justificatif (référence)<input name="justificatif" maxlength="300"></label>'
        '<label class="r52-day"><input type="checkbox" name="confirme_depassement"> Je confirme un retrait supérieur au solde connu ou en espèces '
        '(il a réellement eu lieu)</label>') % (
        matter_options(desk, args.get('carte') or ''), _opt(cpt, COMPTE_DEFAUT), _opt({k: v[1] for k, v in NATURES.items()
                                                                                       if k not in ('contre_ecriture', 'transfert_honoraires')}),
        e(aujourdhui, quote=True), e(aujourdhui, quote=True), _opt(MODES)), 'Inscrire au relevé', cls='q120-inscrire')
    payables = ''
    for x in s['dossiers']:
        if x['solde_cents'] > 0:
            for f in factures_payables(desk, x['matter']):
                payables += '<option value="%s">%s — %s (reste dû %s ; fidéicommis %s)</option>' % (
                    e(f['id'], quote=True), e(f['numero']), e(x['dossier']), e(money(f['du_cents'])), e(money(x['solde_cents'])))
    transfert_f = form('fideicommis/transfert', '<input type="hidden" name="cle" value="%s">' % secrets.token_hex(12) + (
        '<label>Facture émise<select name="facture" required data-c5670="sans"><option value="">Choisir une facture…</option>%s</select></label>'
        '<label>Compte<select name="compte">%s</select></label><label>Date du transfert<input type="date" name="jour" value="%s" max="%s" required></label>'
        '<label>Montant<input name="montant" inputmode="decimal" required></label><label>Mode<select name="mode">%s</select></label>'
        '<label>N° du chèque<input name="numero_cheque" maxlength="40"></label><label>Justificatif (obligatoire)<input name="justificatif" maxlength="300" required></label>'
        ) % (payables, _opt(cpt, COMPTE_DEFAUT), e(aujourdhui, quote=True), e(aujourdhui, quote=True), _opt({'virement': MODES['virement'], 'cheque': MODES['cheque']})),
        'Inscrire le transfert et l’appliquer à la facture', cls='q120-transfert')
    carte = str(args.get('carte') or '')
    j = journal(desk, matter=carte) if carte else journal(desk)
    if carte:
        try:
            _dossier(desk, carte)
        except Stop:
            j = {'ecritures': [], 'partiel': True}
    rows = ''
    for v in reversed(j['ecritures'][-200:]):
        corr = ''
        if v['corrigee_par']:
            corr = '<small class="b53-note">corrigée par n° %d</small>' % v['corrigee_par']
        elif v['nature'] != 'contre_ecriture' and not (v['nature'] == 'transfert_honoraires' and v.get('applique')):
            corr = ('<details class="q120-corriger"><summary>Corriger</summary>%s</details>' % form(
                'fideicommis/contre-ecriture', hidden(ecriture=v['id'], cle=secrets.token_hex(12)) + '<label>Motif de la correction<input name="motif" '
                'maxlength="300" required></label>', 'Inscrire la contre-écriture', cls='b53-inline'))
        if v['nature'] == 'transfert_honoraires' and not v.get('applique'):
            corr += form('fideicommis/appliquer', hidden(ecriture=v['id']), 'Appliquer à la facture', cls='b53-inline')
        rows += ('<tr data-q120-ecriture="%s"%s><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="num">%s</td>'
                 '<td class="num">%s</td><td>%s</td><td>%s</td></tr>') % (
            e(v['id'], quote=True), ' class="q120-alerte"' if v['alertes'] and v['alertes'] != ['justificatif_manquant'] else '', v['numero'], e(v['jour']),
            e(v['nature_libelle']), e(v['dossier']), e(v['client']), e(v['tiers']), e(v['objet'] + (' — motif : ' + v['motif'] if v['motif'] else '')),
            e(v['mode_libelle'] + (' n° ' + v['numero_cheque'] if v['numero_cheque'] else '') + (' (espèces)' if v['especes'] and v['mode'] != 'especes' else '')),
            e(('+' if v['sens'] == 'recette' else '−') + money(v['montant_cents'])), e(money(v['solde_dossier_apres'])),
            e(' ; '.join(v['alertes_libelles']) or (v['justificatif'] or '—')), corr)
    chaines = [verifier_chaine(desk, c) for c in cpt]
    chaine_ok = all(c['ok'] for c in chaines)
    doc_format = ''.join('<li><code>%s</code> — %s</li>' % (e(c), e(l)) for c, l in FORMAT_EXPORT['colonnes'])
    titre_j = 'Carte-client du dossier %s' % carte if carte else 'Journal des recettes et des débours'
    return (couverture_html() +
            '<section class="b53-section q120-soldes" id="q120-soldes"><h2>Fonds détenus pour les clients, par dossier</h2><p class="b53-note">Fonds des clients '
            'en fidéicommis : <strong data-q120-total>%s</strong>. Les fonds du cabinet ne sont pas tenus ici : une somme ne passe au cabinet que par un transfert '
            'sur facture, avec son justificatif. Une avance n’est jamais comptée comme paiement d’une facture.%s</p>'
            '<div class="b53-table-wrap q120-defile"><table class="b53-table"><thead><tr><th scope="col">Dossier</th><th scope="col">Client</th><th scope="col">Recettes</th>'
            '<th scope="col">Débours</th><th scope="col">Solde</th><th scope="col">Alertes</th><th scope="col">Carte-client</th></tr>'
            '</thead><tbody>%s</tbody></table></div></section>'
            '<section class="b53-section" id="q120-inscrire"><h2>Inscrire une recette ou un débours</h2><p class="b53-note">L’écriture se fait dès la réception '
            'ou le retrait (art. 37). Elle n’est jamais modifiée ensuite : une erreur se corrige par une contre-écriture.</p>%s</section>'
            '<section class="b53-section" id="q120-transfert"><h2>Transférer vers une facture</h2><p class="b53-note">Seul ce transfert, justifié, applique une '
            'somme détenue en fidéicommis au paiement d’une facture émise. Il est refusé au-delà du solde du dossier ou du reste dû.</p>%s</section>'
            '<section class="b53-section" id="q120-journal"><h2>%s</h2><p class="b53-note">Chaîne d’empreintes : <strong data-q120-chaine="%s">%s</strong>.%s '
            '<a class="ax-btn ghost" href="%s" data-q120-export>Exporter le relevé (CSV)</a>%s</p>'
            '<div class="b53-table-wrap q120-defile"><table class="b53-table q120-journal"><thead><tr><th scope="col">N°</th><th scope="col">Date</th><th scope="col">Nature</th>'
            '<th scope="col">Dossier</th><th scope="col">Client</th><th scope="col">Payeur ou bénéficiaire</th><th scope="col">Objet</th><th scope="col">Mode</th>'
            '<th scope="col">Montant</th><th scope="col">Solde du dossier</th><th scope="col">Alertes ou justificatif</th><th scope="col">Correction</th></tr></thead>'
            '<tbody>%s</tbody></table></div><details><summary>Format de l’export CSV</summary><p class="b53-note">Encodage : %s. Séparateur : %s. Fins de ligne : %s. '
            'Guillemets : %s. Montants : %s. Dates : %s.</p><ul class="b53-list">%s</ul></details></section></div>') % (
        e(money(s['total_cents'])), ' Lecture partielle : des dossiers réservés sont écartés.' if s['partiel'] else '', lignes_s or
        '<tr><td colspan="7">Aucune écriture.</td></tr>', inscrire_f, transfert_f, e(titre_j), 'ok' if chaine_ok else 'rompue',
        'intacte' if chaine_ok else 'ROMPUE : une écriture a été modifiée hors d’AxiorHub', ' Lecture partielle.' if j['partiel'] else '',
        e(prefix + '/api440/m5653/fideicommis/export', quote=True), (' <a class="ax-btn ghost" href="?vue=fideicommis">Tout le journal</a>' if carte else ''),
        rows or '<tr><td colspan="12">Aucune écriture.</td></tr>', e(FORMAT_EXPORT['encodage']), e(FORMAT_EXPORT['separateur']), e(FORMAT_EXPORT['fin_de_ligne']),
        e(FORMAT_EXPORT['guillemets']), e(FORMAT_EXPORT['montants']), e(FORMAT_EXPORT['dates']), doc_format)

"""5.6.121 (lot PF, constat R2 de l'audit « première impression ») : régime fiscal « sans module fiscal vérifié ».

La facturation suit le droit du CABINET (fournisseur), jamais la langue ni le droit du dossier. Trois régimes :

- ``fr`` : droit français — TVA française qualifiée (``fiscal5653``), inchangée ;
- ``ca`` : droit québécois — TPS, TVQ ou TVH selon le lieu de fourniture (``taxes_ca56120``), inchangé ;
- ``pack`` : tout autre droit (allemand, espagnol, anglais, américain…) — aucun module fiscal vérifié. Une seule ligne de taxe dont le libellé
  et le taux sont lus dans ``metier.json`` du pack de droit (« taux du pack non relu — vérifiez »), modifiables par le cabinet ; un pack sans
  taux (droit des États-Unis) ne propose aucune taxe : saisie libre. Devise et format du profil ; aucune mention légale propre à un pays, et la
  note visible « mentions obligatoires de facture de ce pays à vérifier par un relecteur » ; ni province, ni TPS/TVQ/TVH, ni modèle « Facture
  (Québec) », ni plateforme française de facturation électronique. Une facture n'est émise qu'après la confirmation de l'avocat, document par
  document, que la taxe et les mentions sont conformes à son droit.

5.6.132 : droits OUVERTS (``juridiction56120.DROITS_OUVERTS``) — taux, taux réduits et mentions de facture tirés des textes officiels ; la mention « à
vérifier » reste visible, mais la confirmation document par document n'est plus exigée : elle devient un avertissement. Les autres droits
(États-Unis, autres provinces canadiennes) gardent la confirmation.

Rien n'est inventé : le taux proposé est celui du pack (vérifié à sa source par le lot PK) et reste annoncé « non relu » ; aucune mention, aucun
délai de paiement légal ni aucune pénalité de retard n'est écrit pour un pays.
"""
from decimal import Decimal, InvalidOperation
from html import escape as e
import re

from .common import Stop

REGIME = 'pack'
REGIME_LIBELLE = 'Sans module fiscal vérifié pour ce droit'
NOTE_NON_RELU = 'taux du pack non relu — vérifiez'
NOTE_LUE = 'taux tiré du texte officiel, non relu par un avocat du pays : à vérifier'   # 5.6.132 : droits ouverts
NOTE_CABINET = 'taux réglé par le cabinet'
NOTE_MENTIONS = 'Mentions obligatoires de facture de ce pays à vérifier par un relecteur.'
NOTE_SANS_TAXE = 'Aucune taxe proposée pour ce droit : indiquez-la vous-même si elle s’applique.'
NOTE_AUCUNE = 'Aucune taxe sur ce document.'
CONFIRMATION = ('Aucun module fiscal vérifié pour ce droit : confirmez que la taxe et les mentions de ce document sont conformes à votre droit '
                '(case « Je confirme » de l’éditeur).')
CONFIRMER = 'Je confirme que la taxe et les mentions de ce document sont conformes à mon droit'
REGIME_LIBELLE_OUVERT = 'Taxe du pack de droit, à vérifier'
NOTE_MENTIONS_OUVERT = 'Mentions de facture tirées des textes officiels, non relues par un avocat du pays : à vérifier.'
VERIFIER_OUVERT = 'Vérifiez la taxe et les mentions de ce document avant de l’émettre.'
FACTURX = 'Sans objet : aucun module de facture électronique vérifié pour ce droit ; Word et PDF seulement.'
DELAI_MAXI = 365          # aucun plafond légal d'un pays n'est appliqué (le plafond de 60 jours est celui du droit français)
TRAITEMENTS = {'non_taxable': 'Non taxable'}   # choix d'une ligne (vide : taxe du document)
TRANSPORTS = ('aucun',)   # SuperPDP, B2Brouter et Chorus Pro sont des plateformes françaises
MODELES = {'facture': 'pk:14-facture-neutre', 'avoir': 'pk:15-avoir-neutre'}
ENTETE_LIGNES = '| Prestations | Quantité | Prix unitaire | Taxe | Montant |'
# 5.6.121 (lot PF, constat R6) : aucun catalogue français (prestations, barème, bibliothèque Honorium) proposé pour un autre droit
CATALOGUE_A_FOURNIR = ('Catalogue de prestations de ce droit à fournir (relecteur du pays) : aucun catalogue n’est proposé par défaut ; ajoutez vos '
                       'propres lignes.')
MESSAGES = {
    'fp121_taux_invalide': 'Taux de taxe illisible : indiquez un pourcentage entre 0 et 100 (par exemple 19 ou 7,5).',
    'fp121_libelle_requis': 'Indiquez le nom de la taxe avec son taux (par exemple « VAT »).',
}


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0], '')


# ------------------------------------------------------------------------------------------------ régime
def droit(desk):
    """Droit du cabinet ; ``FR`` sans bureau ou en cas de panne (comportement d'avant)."""
    if desk is None:
        return 'FR'
    try:
        from .juridiction56120 import droit_cabinet
        return droit_cabinet(desk) or 'FR'
    except Exception:   # noqa: BLE001
        return 'FR'


def regime_du_droit(code):
    code = str(code or 'FR')
    return 'fr' if code == 'FR' else ('ca' if code == 'CA-QC' else REGIME)


def regime(desk):
    """``fr``, ``ca`` ou ``pack`` selon le droit du cabinet ; ne lève jamais (panne : ``fr``)."""
    return regime_du_droit(droit(desk))


def est_pack(desk):
    return regime(desk) == REGIME


def ouvert(code):
    """5.6.132 : droit ouvert (règles tirées des textes officiels) ; faux en cas de panne (comportement prudent d'avant)."""
    try:
        from .juridiction56120 import droit_ouvert
        return droit_ouvert(code)
    except Exception:   # noqa: BLE001
        return False


def regime_libelle(code):
    return REGIME_LIBELLE_OUVERT if ouvert(code) else REGIME_LIBELLE


def note_taux(code):
    return NOTE_LUE if ouvert(code) else NOTE_NON_RELU


def note_mentions(code):
    return NOTE_MENTIONS_OUVERT if ouvert(code) else NOTE_MENTIONS


# ------------------------------------------------------------------------------------------------ taxe du pack, taxe du cabinet
def taux_lu(valeur):
    """Taux en pourcentage (``'19'``, ``'7.5'``) ; ``''`` si vide ; ``Stop`` si illisible ou hors de 0 à 100 (trois décimales au plus)."""
    brut = re.sub(r'\s|%', '', str(valeur if valeur is not None else '')).replace(',', '.')
    if not brut:
        return ''
    try:
        t = Decimal(brut)
    except InvalidOperation:
        raise Stop('fp121_taux_invalide') from None
    if not t.is_finite() or t < 0 or t > 100 or t.as_tuple().exponent < -3:
        raise Stop('fp121_taux_invalide')
    return format(t.normalize(), 'f')


def taxe_du_pack(desk, code=None):
    """Taxe proposée par le pack du droit (``metier.json``, version du cabinet si elle existe) : ``{'libelle', 'taux', 'source', 'note'}`` ;
    libellé et taux vides si le pack n'en donne pas (droit des États-Unis) ou s'il est écarté."""
    code = code or droit(desk)
    try:
        from .packs56121 import piece
        m = piece(desk, code, 'metier.json') or {}
    except Exception:   # noqa: BLE001
        m = {}
    t = m.get('taxes') or {}
    libelle = str(t.get('nom') or '').strip()
    try:
        taux = taux_lu(t.get('taux_standard'))
    except Stop:
        taux = ''
    if not libelle or not taux:
        libelle, taux = '', ''
    return {'libelle': libelle, 'taux': taux, 'source': str(t.get('source') or ''), 'note': str(t.get('note') or ''), 'code': str(code or '')}


def complements(desk, code=None):
    """5.6.132 : taux réduits et mentions de facture du pack d'un droit ouvert (``{'reduits', 'mentions', 'source', 'note'}``) ; vides sinon."""
    code = code or droit(desk)
    vide = {'reduits': [], 'mentions': [], 'source': '', 'note': ''}
    if not ouvert(code):
        return vide
    try:
        from .packs56121 import piece
        m = piece(desk, code, 'metier.json') or {}
    except Exception:   # noqa: BLE001
        return vide
    t, f = m.get('taxes') or {}, m.get('facture') or {}
    return {'reduits': [dict(r) for r in t.get('taux_reduits') or [] if isinstance(r, dict)], 'mentions': [str(x) for x in f.get('mentions') or []],
            'source': str(f.get('reference_controle') or ''), 'note': str(t.get('note') or '')}


def taxe_cabinet(desk, ent=None):
    """Taxe appliquée par défaut aux documents du cabinet : réglage du cabinet s'il existe, sinon celle du pack (« non relue »).
    ``origine`` : ``cabinet``, ``pack`` ou ``aucune``."""
    fis = ((ent or {}).get('fiscal') if ent is not None else None)
    if fis is None:
        try:
            from .facturation5653 import entity
            fis = entity(desk)['fiscal']
        except Exception:   # noqa: BLE001
            fis = {}
    pack = taxe_du_pack(desk)
    if fis.get('taxe_pack_reglee'):
        libelle, taux = str(fis.get('taxe_libelle') or ''), str(fis.get('taxe_taux') or '')
        return {'libelle': libelle, 'taux': taux, 'origine': 'cabinet' if (libelle and taux) else 'aucune', 'source': '', 'note': NOTE_CABINET,
                'code': pack['code'], 'par': fis.get('taxe_reglee_par', ''), 'le': fis.get('taxe_reglee_le', '')}
    return {**pack, 'origine': 'pack' if pack['taux'] else 'aucune', 'note': note_taux(pack['code']) if pack['taux'] else NOTE_SANS_TAXE}


def lire_reglage(data, fis, acteur, maintenant):
    """Réglage de la taxe par le cabinet (``taxe_libelle``, ``taxe_taux`` ; ``taxe_origine=pack`` : revenir à la taxe du pack). Modifie ``fis``."""
    if str(data.get('taxe_origine') or '') == 'pack':
        for k in ('taxe_libelle', 'taxe_taux', 'taxe_pack_reglee', 'taxe_reglee_par', 'taxe_reglee_le'):
            fis.pop(k, None)
        return fis
    if 'taxe_libelle' not in data and 'taxe_taux' not in data:
        return fis
    libelle = re.sub(r'\s+', ' ', str(data.get('taxe_libelle') or '')).strip()[:60]
    taux = taux_lu(data.get('taxe_taux'))
    if taux and not libelle:
        raise Stop('fp121_libelle_requis')
    if libelle and not taux:
        raise Stop('fp121_taux_invalide')
    fis.update(taxe_libelle=libelle, taxe_taux=taux, taxe_pack_reglee=True, taxe_reglee_par=acteur, taxe_reglee_le=maintenant)
    return fis


def libelle_taxe(t):
    """« Umsatzsteuer 19 % (taux du pack non relu — vérifiez) » ; « Aucune taxe proposée… » sans taux."""
    if not t.get('taux'):
        return NOTE_SANS_TAXE if t.get('origine') != 'cabinet' else NOTE_AUCUNE
    return '%s %s %% (%s)' % (t['libelle'], t['taux'], NOTE_CABINET if t.get('origine') == 'cabinet' else note_taux(t.get('code')))


# ------------------------------------------------------------------------------------------------ calcul
def calculer(desk, ent, snap, lines):
    """Profil fiscal (forme de ``fiscal5653.qualify``) et ventilation d'un document du régime ``pack``. Taux du document : choix de l'avocat
    pour ce document, sinon taux figé d'une facture d'origine (avoir), sinon taxe du cabinet. Une ligne « non taxable » n'est pas taxée."""
    from . import fiscal5653
    fige = snap.get('pack_fige') or {}
    base = dict(fige) if fige else taxe_cabinet(desk, ent)
    choix = snap.get('choix_fiscal') or {}
    code = base.get('code') or droit(desk)
    bloquants, avertissements = [], [note_mentions(code)]
    taux = base.get('taux') or ''
    if str(choix.get('taux') if choix.get('taux') is not None else '').strip() and not fige:
        try:
            taux = taux_lu(choix['taux'])
        except Stop:
            bloquants.append(MESSAGES['fp121_taux_invalide'])
    libelle = base.get('libelle') or ''
    if taux and not libelle:
        libelle = 'Taxe'
    if taux and Decimal(taux) > 0:
        cat, rate = 'S', taux
    else:
        cat, rate = 'O', '0'
    if base.get('origine') == 'pack' and taux:
        avertissements.insert(0, '%s %s %% : %s.' % (libelle, taux, note_taux(code)))
    elif base.get('origine') == 'aucune' and not taux:
        avertissements.insert(0, NOTE_SANS_TAXE)
    if snap.get('kind') in ('facture', 'avoir') and not choix.get('confirme'):
        if ouvert(code):
            avertissements.append(VERIFIER_OUVERT)
        else:
            bloquants.append(CONFIRMATION)
    taxables = [dict(l, categorie_tva=('O' if l.get('traitement_taxes') == 'non_taxable' else cat)) for l in lines]
    fis = {'regime': REGIME, 'regime_libelle': regime_libelle(code), 'perimetre': REGIME, 'categorie_tva': cat, 'taux': rate, 'mention': '', 'fondement': '',
           'source': base.get('source') or '', 'tva_sur_debits': False, 'verifie_le': '', 'bloquants': bloquants, 'avertissements': avertissements,
           'taxe_pack': {'libelle': libelle, 'taux': taux, 'origine': base.get('origine') or ('cabinet' if fige else 'aucune'), 'code': base.get('code') or '',
                         'source': base.get('source') or '', 'document': bool(str(choix.get('taux') if choix.get('taux') is not None else '').strip() and not fige)}}
    breakdown = fiscal5653.vat_breakdown(taxables, fis) if lines else []
    for v in breakdown:
        v['code'] = libelle if v['categorie'] == 'S' else ''
    return fis, breakdown


def taxe_figee(fis):
    """Taxe figée d'un document (reprise par son avoir)."""
    t = (fis or {}).get('taxe_pack') or {}
    return {'libelle': t.get('libelle') or '', 'taux': t.get('taux') or '', 'origine': t.get('origine') or 'aucune', 'source': t.get('source') or '',
            'code': t.get('code') or ''}


# ------------------------------------------------------------------------------------------------ montants et textes
def montant(desk, cents, devise=None, locale=None):
    """Montant dans la devise et le format du profil du cabinet (``£1,234.56``, ``$1,234.56``, ``1.234,56 €``)."""
    from . import profil56120 as P
    from .identites56120 import montant as m
    return m(int(cents or 0), devise or P.devise(desk), locale or P.locale(desk))


def ventilation_texte(snap, money):
    out = []
    for v in (snap.get('totaux') or {}).get('ventilation') or []:
        if v['categorie'] == 'S':
            out.append('%s %s %% sur %s : %s' % (v.get('code') or 'Taxe', str(v['taux']), money(v['base_ht_cents']), money(v['tva_cents'])))
    return '; '.join(out) or 'Aucune taxe.'


def gel(desk):
    """Devise et format figés à l'émission (le document émis ne dépend plus du profil courant)."""
    from . import profil56120 as P
    return {'devise': P.devise(desk), 'locale': P.locale(desk)}


def valeurs(desk, d, ent, cli, number):
    """Variables du modèle neutre (facture et avoir) : montants du profil, taxe ventilée, coordonnées bancaires saisies, aucune mention légale
    propre à un pays (pénalités, plafonds, identifiants nationaux)."""
    snap = d['snapshot']
    t = snap['totaux']
    g = (snap.get('emis') or {}).get('pack') or gel(desk)

    def money(c):
        return montant(desk, c, g['devise'], g['locale'])
    ident = ent['identite']
    debours = [l for l in snap['lignes'] if l['nature'] == 'debours']
    banque = str(ident.get('banque') or ident.get('iban') or '').strip()
    vent = ventilation_texte(snap, money)
    return {
        'titre_document': 'AVOIR' if d['kind'] == 'avoir' else 'FACTURE', 'numero_document': number or None,
        'cabinet_identifiant_fiscal': ('Identifiant fiscal : %s' % ident['tva']) if ident.get('tva') else '',
        'client_identifiant_fiscal': ('Identifiant fiscal du client : %s' % cli['vat_number']) if cli.get('vat_number') else '',
        'ventilation_taxes': vent, 'ventilation_tva': vent, 'mentions_taxes': '', 'mentions_tva': '',
        'debours_pack': 'aucun' if not debours else money(sum(l['montant_ht_cents'] for l in debours)),
        'total_ht': money(t['ht_cents']), 'total_ttc': money(t['ttc_cents']), 'net_a_payer': money(t['net_a_payer_cents']),
        'forfait_ht': money(t['ht_cents']), 'forfait_ttc': money(t['ttc_cents']), 'devise': g['devise'],
        'imputation_acomptes_factures': '; '.join('Facture %s déduite : %s' % (i['numero'], money(i['montant_ttc_cents'])) for i in snap['imputations']) or '',
        'coordonnees_bancaires': ('Coordonnées bancaires : %s' % banque) if banque else '',
        'interets_retard': snap['textes'].get('interets_retard') or '', 'clause_retard_adaptee_client': snap['textes'].get('interets_retard') or '',
        'facture_origine_si_applicable': ('Rectifie la facture %s.' % snap['textes']['facture_origine']) if d['kind'] == 'avoir' and snap['textes'].get(
            'facture_origine') else '',
    }


# Variables qui peuvent rester vides dans un document du régime ``pack`` (aucune mention propre au droit français ou québécois n'est exigée)
VIDES = ('cabinet_identifiant_fiscal', 'client_identifiant_fiscal', 'mentions_taxes', 'mentions_tva', 'coordonnees_bancaires', 'interets_retard',
         'clause_retard_adaptee_client', 'facture_origine_si_applicable', 'cabinet_siren', 'cabinet_siret', 'cabinet_tva', 'client_siren_si_applicable',
         'client_tva_si_applicable', 'iban', 'barreau', 'debours_qualifies', 'categorie_operation')
REQUIS = ('cabinet_identite', 'cabinet_adresse', 'client_identite', 'client_adresse', 'total_ttc', 'modalites_paiement')


def valeurs_communes(desk, snap):
    """Devis, convention, lettre de mission : montants du profil et taxe du pack (les modèles restent ceux du cabinet)."""
    t = snap['totaux']

    def money(c):
        return montant(desk, c)
    vent = ventilation_texte(snap, money)
    return {'total_ht': money(t['ht_cents']), 'total_ttc': money(t['ttc_cents']), 'net_a_payer': money(t['net_a_payer_cents']), 'forfait_ht': money(t['ht_cents']),
            'forfait_ttc': money(t['ttc_cents']), 'ventilation_tva': vent, 'mentions_tva': '', 'devise': gel(desk)['devise'],
            'clause_retard_adaptee_client': snap['textes'].get('interets_retard') or ''}


def lignes(desk, d):
    """Lignes d'un document du régime ``pack`` : montants du profil, colonne « Taxe » (taux ou « non taxable »)."""
    snap = d['snapshot']
    g = (snap.get('emis') or {}).get('pack') or gel(desk)
    fis = snap['fiscal']
    taux = (fis.get('taxe_pack') or {}).get('taux') or ''
    out = []
    for l in snap['lignes']:
        if l.get('traitement_taxes') == 'non_taxable':
            col = 'non taxable'
        else:
            col = ('%s %%' % taux) if taux and fis.get('categorie_tva') == 'S' else 'aucune'
        out.append({'libelle': l['libelle'] + (' (%s)' % l['periode'] if l.get('periode') else ''), 'qte': ('%s h' % l['quantite']) if l['unite'] == 'heure' else l['quantite'],
                    'prix_ht': montant(desk, l['prix_unitaire_ht_cents'], g['devise'], g['locale']), 'tva': col,
                    'montant_ht': montant(desk, l['montant_ht_cents'], g['devise'], g['locale'])})
    return out


def _neutre_ou_importe(t):
    return t.get('origin') == 'import' or t.get('territoire') == 'neutre'


def modele(desk, kind):
    """Modèle d'une facture ou d'un avoir : celui choisi par le cabinet s'il est importé par lui ou neutre (jamais un modèle de base français
    ou québécois, qui portent les mentions de leur droit), sinon le modèle neutre."""
    if kind not in MODELES:
        return None
    from . import modeles5653 as models
    items = models.listing(desk, kind)
    choisi = (desk.settings('modeles5653:choix', {}) or {}).get(kind)
    for t in items:
        if t['id'] == choisi and _neutre_ou_importe(t):
            return t
    return next((t for t in items if t['id'] == MODELES[kind]), None)


def modele_visible(desk, t):
    """Liste des modèles des Réglages : modèles neutres pour le régime ``pack`` seulement ; modèles du Québec jamais pour lui."""
    r = regime(desk)
    if t.get('territoire') == 'neutre':
        return r == REGIME
    if t.get('territoire') == 'CA-QC':
        return r != REGIME
    if r == REGIME and t.get('kind') in MODELES and not _neutre_ou_importe(t):
        return False                                           # facture et avoir de base français (SIREN, TVA, « HT »)
    return True


# ------------------------------------------------------------------------------------------------ écrans
def bibliotheque_importee(desk):
    """Vrai si le cabinet a importé sa propre bibliothèque Honorium (elle reste proposée quel que soit le droit)."""
    try:
        from pathlib import Path
        return (Path(desk.c.get('state_dir', '.')) / 'honoraires5653' / 'bibliotheque.json').is_file()
    except Exception:   # noqa: BLE001
        return False


def note_html(code=None):
    return '<p class="b53-note fp121-note" role="note" data-fp121-mentions>%s</p>' % e(note_mentions(code))


def _complements_html(desk, code):
    c = complements(desk, code)
    out = ''
    if c['note']:
        out += '<p class="b53-note" data-fp132-note>%s</p>' % e(c['note'])
    if c['reduits']:
        out += '<details data-fp132-reduits><summary>Taux réduits du pack</summary><ul>%s</ul></details>' % ''.join(
            '<li><span>%s %%</span> · <span>%s</span> · <a href="%s" rel="noopener noreferrer" target="_blank">Source officielle</a></li>' % (
                e(str(r.get('taux') or '').replace('.', ',')), e(str(r.get('objet') or '')), e(str(r.get('source') or ''), quote=True)) for r in c['reduits'])
    if c['mentions']:
        out += '<details data-fp132-mentions><summary>Mentions de facture du pays</summary><ul>%s</ul>%s</details>' % (
            ''.join('<li>%s</li>' % e(x) for x in c['mentions']),
            ('<p><a href="%s" rel="noopener noreferrer" target="_blank">Source officielle</a></p>' % e(c['source'], quote=True)) if c['source'] else '')
    return out


def reglages_html(desk, ent, field):
    """Réglages › Cabinet émetteur : taxe des documents (libellé et taux du pack, modifiables), note sur les mentions ; aucun champ français."""
    t = taxe_cabinet(desk, ent)
    pack = taxe_du_pack(desk)
    src = ('<a href="%s" rel="noopener noreferrer" target="_blank">source du pack</a>' % e(pack['source'], quote=True)) if pack['source'] else ''
    propose = ('Taxe proposée par le pack de droit : %s %s %% (%s)' % (e(pack['libelle']), e(pack['taux']), e(note_taux(pack['code'])))) if pack['taux'] else e(NOTE_SANS_TAXE)
    retour = ('<label class="r52-day"><input type="checkbox" name="taxe_origine" value="pack"> Revenir à la taxe proposée par le pack</label>'
              if t['origine'] == 'cabinet' or (t.get('note') == NOTE_CABINET) else '')
    return ('<fieldset class="fp121-taxe" data-fp121-taxe="%s"><legend>Taxe des documents — %s</legend><p class="b53-note">%s%s</p>%s%s%s%s</fieldset>') % (
        e(t['origine'], quote=True), e(regime_libelle(pack['code'])), propose, (' · ' + src) if src else '',
        field('taxe_libelle', 'Nom de la taxe (vide : aucune taxe)', t['libelle']), field('taxe_taux', 'Taux (%)', t['taux']), retour, _complements_html(desk, pack['code']) + note_html(pack['code']))


def editeur_html(snap, money, editable):
    """Éditeur d'un document du régime ``pack`` : taxe du document (taux modifiable pour ce document), note sur les mentions, confirmation."""
    fis = snap.get('fiscal') or {}
    t = fis.get('taxe_pack') or {}
    dis = '' if editable else ' disabled'
    choix = snap.get('choix_fiscal') or {}
    taux_doc = str(choix.get('taux') or '') if t.get('document') else ''
    etat = ('%s %s %%' % (t.get('libelle') or 'Taxe', t['taux'])) if t.get('taux') else NOTE_AUCUNE
    code = t.get('code')
    origine = {'pack': note_taux(code), 'cabinet': NOTE_CABINET}.get(t.get('origine'), '')
    total = (snap.get('totaux') or {}).get('tva_cents', 0)
    return ('<fieldset class="fp121-doc" data-fp121-regime="pack"><legend>Taxe de ce document — %s</legend><p class="b53-note">%s%s · taxes : %s</p>'
            '<label>Taux pour ce document (%%, vide : taxe du cabinet)<input name="taux_doc" value="%s" inputmode="decimal" maxlength="8"%s></label>'
            '<input type="hidden" name="regime_doc" value="auto">%s%s</fieldset>') % (
        e(regime_libelle(code)), e(etat), (' (%s)' % e(origine)) if origine else '', e(money(total)), e(taux_doc, quote=True), dis,
        ('<p class="b53-note" data-fp132-verifier>%s</p>' % e(VERIFIER_OUVERT)) if ouvert(code) else
        '<label class="r52-day"><input type="checkbox" name="confirme_doc"%s%s> %s</label>' % (' checked' if choix.get('confirme') else '', dis, e(CONFIRMER)),
        note_html(code))


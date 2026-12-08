"""5.6.118 (lot D) : connecteur Invoice Ninja des brouillons de devis et de factures (API ``/api/v1``) — voie privilégiée.

Contrat avec l'exécuteur du lot I3 (``executeur56118._etat_invoice_ninja``) : ``disponibilite(desk, owner, role)`` rend
``{'etat': 'disponible' | 'absente' | 'sans_accord' | 'refus_droit' | 'refus_confidentialite' | 'controle_indisponible', 'motif': …}``.
L'exécuteur exige EN PLUS l'accord de l'administrateur (``invoice_ninja.enabled`` et ``invoice_ninja.write_enabled``, désactivé par défaut).

Écriture (``brouillon``), toujours par ``facturation5614.InvoiceNinjaClient`` (liste d'opérations permises, champs d'envoi interdits, journal
des opérations ``invoice_ninja_ops5614`` avec clé d'idempotence, rapprochement après coupure) :
1. disponibilité relue (droit « facturation », politique des données, accord de l'administrateur) : un refus n'est jamais contourné ;
2. client recherché AVANT toute création : SIREN (``id_number``), puis numéro de TVA (``vat_number``), puis nom exact (normalisé) ; plusieurs
   clients de même nom sans identifiant : question (« lequel ? »), jamais un choix ; absent : créé avec les seules données de la fiche validée ;
3. devis (``quote``) ou facture (``invoice``) créé EN BROUILLON, identifiant local = fiche + empreinte de la fiche validée : après une
   coupure (réponse perdue), la reprise retrouve le brouillon par sa référence de corrélation (notes privées) au lieu d'en créer un second ;
4. relecture distante : client, lignes, montant TTC (calculé par AxiorHub), date, échéance, statut « brouillon » exigé ; un écart est nommé.

Jamais d'envoi, jamais de marquage « envoyé » ou « payé », jamais de conversion : aucune de ces routes n'est permise par l'adaptateur.
PDF : ``telecharger_pdf`` (lecture seule) ; le contrôle « PDF rouvert » est fait par ``factures56118``.
5.6.119 (R02) : ``relire`` relit un brouillon déjà créé (statut, client, PDF) pour « Vérifier chez le prestataire » — client SANS droit
d'écriture, configuration, droit « facturation » et politique des données exigés (``disponibilite_lecture``), pas l'accord d'écriture.
"""
from decimal import Decimal
import hashlib
import json
import re

from .common import Stop, fold

PAYS_FRANCE = '250'          # code ISO 3166 numérique de la France (champ ``country_id`` d'Invoice Ninja)
ENTITES = {'devis': 'quote', 'facture': 'invoice'}
CHEMINS_UI = {'quote': 'quotes', 'invoice': 'invoices'}


def _cfg(desk):
    cfg = desk.c.get('invoice_ninja') if isinstance(getattr(desk, 'c', None), dict) else None
    return cfg if isinstance(cfg, dict) else {}


def disponibilite(desk, owner, role, dossier=''):
    """État du connecteur pour cette personne (lecture seule, aucun appel réseau)."""
    cfg = _cfg(desk)
    if not (cfg.get('enabled') and cfg.get('base_url') and cfg.get('api_token_file')):
        return {'etat': 'absente', 'motif': 'invoice_ninja_non_configure'}
    if not cfg.get('write_enabled'):
        return {'etat': 'sans_accord', 'motif': 'sans_accord'}
    try:
        _droit(desk, owner, role)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'etat': 'controle_indisponible' if code == 'controle_acces_indisponible' else 'refus_droit', 'motif': code}
    try:
        from .executeur56118 import _politique
        refus = _politique(desk, 'invoice_ninja', 'facturation', owner, role, dossier, labels=('factures',))
    except Exception:   # noqa: BLE001 — politique illisible : échec fermé
        return {'etat': 'controle_indisponible', 'motif': 'controle_indisponible'}
    if refus is not None:
        return {'etat': refus.etat, 'motif': refus.motif}
    return {'etat': 'disponible', 'motif': ''}


def _droit(desk, owner, role):
    """Droit « facturation » de la personne (administrateur : toujours) ; un assistant sans ce droit ne crée rien."""
    if role == 'administrateur':
        return
    from .membres5650 import effective_rights
    try:
        droits = effective_rights(desk.c['state_dir'], owner, role)
    except Stop:
        raise Stop('controle_acces_indisponible') from None
    if not droits.get('facturation'):
        raise Stop('role_insuffisant')


def lien(desk, entite, remote_id):
    """Adresse pour ouvrir le brouillon dans Invoice Ninja (``invoice_ninja.ui_url`` si l'interface est ailleurs que l'API)."""
    cfg = _cfg(desk)
    base = str(cfg.get('ui_url') or cfg.get('base_url') or '').rstrip('/')
    if not re.match(r'^https?://', base):
        return ''
    from urllib.parse import quote
    return '%s/%s/%s/edit' % (base, CHEMINS_UI[entite], quote(str(remote_id), safe=''))


# ======================================================================================== client : recherche avant création
def _nom(v):
    return re.sub(r'[^a-z0-9]+', ' ', fold(str(v or ''))).strip()


def _tva(v):
    return re.sub(r'[^A-Z0-9]', '', str(v or '').upper())


def _identifiants_coherents(distant, fiche):
    """Un critère de correspondance ne masque jamais la contradiction d'un autre."""
    for champ, cle, normaliser in (('id_number', 'siren', lambda v: re.sub(r'\D', '', str(v or ''))),
                                   ('vat_number', 'tva', _tva)):
        attendu, recu = normaliser(fiche.get(cle)), normaliser(distant.get(champ))
        if attendu and recu and attendu != recu:
            raise Stop('client_identifiants_contradictoires')


def rechercher_client(client, fiche_client):
    """Client existant : (objet distant, critère) ou (None, ''). Ordre : SIREN, puis TVA, puis nom exact. Plusieurs clients du même nom
    sans identifiant commun : ``Stop('client_homonymes_a_choisir')`` (l'avocat choisit dans Invoice Ninja ou complète le SIREN)."""
    siren = re.sub(r'\D', '', str(fiche_client.get('siren') or ''))
    tva = _tva(fiche_client.get('tva'))
    nom = _nom(fiche_client.get('denomination'))
    if siren:
        trouves = [r for r in client.list_all('client', {'filter': siren}) if re.sub(r'\D', '', str(r.get('id_number') or '')) == siren]
        if len(trouves) == 1:
            _identifiants_coherents(trouves[0], fiche_client)
            return trouves[0], 'siren'
        if len(trouves) > 1:
            raise Stop('client_plusieurs_fiches_meme_siren')
    if tva:
        trouves = [r for r in client.list_all('client', {'filter': tva}) if _tva(r.get('vat_number')) == tva]
        if len(trouves) == 1:
            _identifiants_coherents(trouves[0], fiche_client)
            return trouves[0], 'tva'
        if len(trouves) > 1:
            raise Stop('client_plusieurs_fiches_meme_tva')
    if nom:
        trouves = [r for r in client.list_all('client', {'filter': re.sub(r'\s+', ' ', str(fiche_client.get('denomination') or '')).strip()[:80]})
                   if _nom(r.get('name')) == nom]
        if siren:      # un client de même nom mais d'un AUTRE SIREN n'est pas ce client
            trouves = [r for r in trouves if not re.sub(r'\D', '', str(r.get('id_number') or '')) or re.sub(r'\D', '', str(r.get('id_number'))) == siren]
        if len(trouves) == 1:
            _identifiants_coherents(trouves[0], fiche_client)
            return trouves[0], 'nom'
        if len(trouves) > 1:
            raise Stop('client_homonymes_a_choisir')
    return None, ''


def _corps_client(fiche_client, local_id):
    c = fiche_client
    contact = str(c.get('contact') or '').strip()
    prenom, _, nom = contact.partition(' ') if ' ' in contact else ('', '', contact)
    corps = {'name': str(c['denomination'])[:120], 'private_notes': 'AxiorHub:' + local_id, 'country_id': PAYS_FRANCE, 'contacts': []}
    if c.get('courriel'):
        corps['contacts'] = [{'first_name': prenom[:60], 'last_name': nom[:60], 'email': str(c['courriel'])[:120]}]
    for cle, champ in (('adresse', 'address1'), ('code_postal', 'postal_code'), ('ville', 'city'), ('siren', 'id_number'), ('tva', 'vat_number')):
        if str(c.get(cle) or '').strip():
            corps[champ] = str(c[cle]).strip()[:120]
    return corps


def assurer_client(client, fiche_client, avant_ecriture=None):
    """Client Invoice Ninja de la fiche : retrouvé (SIREN, TVA, nom exact) ou créé. Rend (identifiant, critère ou « cree » / « rapproche »)."""
    trouve, critere = rechercher_client(client, fiche_client)
    if trouve is not None:
        return str(trouve['id']), critere, str(trouve.get('name') or '')
    if not str(fiche_client.get('denomination') or '').strip():
        raise Stop('denomination_client_requise')
    identite = '|'.join((re.sub(r'\D', '', str(fiche_client.get('siren') or '')), _tva(fiche_client.get('tva')), _nom(fiche_client.get('denomination'))))
    local_id = 'f118client:' + hashlib.sha256(identite.encode('utf-8')).hexdigest()[:24]
    if avant_ecriture is not None:
        avant_ecriture()
    cree, _cle, comment = client.create('client', _corps_client(fiche_client, local_id), local_id)
    return str(cree['id']), comment, str(cree.get('name') or fiche_client['denomination'])


# ======================================================================================== brouillon
def _lignes(fiche):
    out = []
    for l in fiche['lignes']:
        libelle = str(l['libelle'])
        if str(l.get('references') or '').strip():
            libelle += ' — ' + str(l['references']).strip()
        out.append({'product_key': 'Honoraires', 'notes': libelle[:500], 'quantity': float(int(l['quantite'])),
                    'cost': float(Decimal(int(l['prix_ht_centimes'])) / 100), 'tax_name1': 'TVA', 'tax_rate1': float(Decimal(int(l['tva_pour_mille'])) / 10)})
    return out


def corps_brouillon(fiche, client_id, local_id, totaux):
    """Charge du brouillon : uniquement des champs de création (aucun champ d'envoi, de marquage ni de paiement)."""
    from datetime import date, timedelta
    jour = date.fromisoformat(fiche['date'])
    corps = {'client_id': client_id, 'date': fiche['date'], 'line_items': _lignes(fiche), 'private_notes': 'AxiorHub:' + local_id,
             'public_notes': str(fiche.get('mentions') or '')[:2000]}
    if int(fiche.get('echeance_jours') or 0) > 0:
        corps['due_date'] = (jour + timedelta(days=int(fiche['echeance_jours']))).isoformat()
    attendu = dict(corps, expected_amount=Decimal(int(totaux['ttc_centimes'])) / 100)
    return corps, attendu


def brouillon(desk, owner, role, fiche, cle, http=None, dossier='', avant_ecriture=None):
    """Devis ou facture EN BROUILLON pour une fiche validée. ``cle`` : identifiant stable de la fiche validée (fiche + empreinte).

    Rend {'etat': 'brouillon', 'entite', 'id', 'numero', 'reference', 'client', 'client_id', 'client_comment', 'total_ttc_centimes',
    'lien', 'comment' ('cree' | 'rapproche' | 'deja_confirme'), 'ecarts': [...], 'verifie': bool}. Lève ``Stop`` (refus, coupure : « à
    rapprocher », réponse invalide) ; une écriture incertaine n'est jamais rejouée à l'aveugle (le journal impose le rapprochement)."""
    from .executeur56118 import totaux as calculer
    from .facturation5614 import InvoiceNinjaClient, check_lines
    etat = disponibilite(desk, owner, role, dossier)
    if etat['etat'] != 'disponible':
        raise Stop('invoice_ninja_' + etat['etat'] + ':' + etat['motif'])
    entite = ENTITES[fiche['type']]
    client = InvoiceNinjaClient(desk, http, write=True)
    client_id, client_comment, client_nom = assurer_client(client, fiche['client'], avant_ecriture=avant_ecriture)
    local_id = 'f118:' + str(cle)[:60]
    t = calculer(fiche['lignes'])
    corps, attendu = corps_brouillon(fiche, client_id, local_id, t)
    if avant_ecriture is not None:
        avant_ecriture()
    cree, _op, comment = client.create(entite, corps, local_id)
    relu = client.get_one(entite, str(cree['id']))
    ecarts = check_lines(relu, attendu, client_id, Decimal(int(t['ht_centimes'])) / 100)
    statut = relu.get('status_id')
    if statut is None:
        ecarts.append('statut absent')
    elif str(statut) != '1':
        ecarts.append('statut non brouillon')
    numero = str(relu.get('number') or '')
    try:
        montant = int((Decimal(str(relu.get('amount'))) * 100).to_integral_value())
    except Exception:   # noqa: BLE001 — montant illisible : écart nommé
        montant = None
        if 'montant total illisible' not in ecarts:
            ecarts.append('montant total illisible')
    desk.audit('invoice_ninja56118_brouillon', {'entite': entite, 'remote_id': str(relu['id']), 'comment': comment, 'client': client_comment,
                                                'ecarts': len(ecarts), 'envoye': False})
    return {'etat': 'brouillon' if str(statut) == '1' else 'non_brouillon', 'entite': entite, 'id': str(relu['id']), 'numero': numero,
            'reference': numero or str(relu['id']), 'client': client_nom, 'client_id': client_id, 'client_comment': client_comment,
            'total_ttc_centimes': montant, 'lien': lien(desk, entite, str(relu['id'])), 'comment': comment, 'ecarts': ecarts,
            'verifie': not ecarts and montant == t['ttc_centimes']}


def disponibilite_lecture(desk, owner, role, dossier=''):
    """5.6.119 (R02) : la relecture d'un brouillon existant demande la configuration, le droit « facturation » et la politique des données ;
    PAS l'accord d'écriture (rien n'est écrit). Même forme que ``disponibilite``."""
    cfg = _cfg(desk)
    if not (cfg.get('enabled') and cfg.get('base_url') and cfg.get('api_token_file')):
        return {'etat': 'absente', 'motif': 'invoice_ninja_non_configure'}
    try:
        _droit(desk, owner, role)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'etat': 'controle_indisponible' if code == 'controle_acces_indisponible' else 'refus_droit', 'motif': code}
    try:
        from .executeur56118 import _politique
        refus = _politique(desk, 'invoice_ninja', 'facturation', owner, role, dossier, labels=('factures',))
    except Exception:   # noqa: BLE001 — politique illisible : échec fermé
        return {'etat': 'controle_indisponible', 'motif': 'controle_indisponible'}
    if refus is not None:
        return {'etat': refus.etat, 'motif': refus.motif}
    return {'etat': 'disponible', 'motif': ''}


def relire(desk, owner, role, entite, remote_id, dossier='', http=None):
    """5.6.119 (R02) : relecture d'un brouillon déjà créé — statut, client et PDF tels qu'Invoice Ninja les rend MAINTENANT. Lecture seule
    (client sans droit d'écriture : aucune création, aucun envoi, aucun marquage possible). Rend {'statut', 'client_id', 'numero', 'pdf'} ;
    ``pdf`` vaut None si le PDF seul n'a pas pu être lu. Lève ``Stop`` (non disponible) ou ``NinjaError`` (404 : objet absent, 401/403)."""
    from .facturation5614 import InvoiceNinjaClient
    if entite not in CHEMINS_UI:
        raise Stop('entite_sans_pdf')
    etat = disponibilite_lecture(desk, owner, role, dossier)
    if etat['etat'] != 'disponible':
        raise Stop('invoice_ninja_' + etat['etat'] + ':' + etat['motif'])
    client = InvoiceNinjaClient(desk, http)
    objet = client.get_one(entite, str(remote_id))
    try:
        pdf = client.telecharger_pdf(entite, str(remote_id))
    except Stop:
        pdf = None
    desk.audit('invoice_ninja56118_relecture', {'entite': entite, 'remote_id': str(remote_id), 'pdf': pdf is not None})
    return {'statut': str(objet.get('status_id') if objet.get('status_id') is not None else ''), 'client_id': str(objet.get('client_id') or ''),
            'numero': str(objet.get('number') or ''), 'pdf': pdf}


def telecharger_pdf(desk, entite, remote_id, http=None):
    """PDF du brouillon tel qu'Invoice Ninja le rend (lecture seule)."""
    from .facturation5614 import InvoiceNinjaClient
    return InvoiceNinjaClient(desk, http).telecharger_pdf(entite, remote_id)


def resume_cle(fiche):
    """Empreinte courte et stable d'une fiche (clé d'idempotence de l'écriture)."""
    return hashlib.sha256(json.dumps(fiche, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()[:16]

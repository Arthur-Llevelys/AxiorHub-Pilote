"""5.6.120 (lot QB, cahier Québec § 15.3) : registre des règles de délai du Québec, calcul selon le C.p.c. et ordonnances propres au dossier.

Aucun modèle de langage n'intervient : les règles sont des DONNÉES versionnées (``data/regles_delais_caqc56120.json``), chacune avec son
territoire, son tribunal, sa matière, son événement déclencheur, ses conditions, ses exceptions, sa SOURCE (référence précise, statut de
vérification) et sa PÉRIODE d'application (début, fin). Le registre ne contient que des règles dont la source a été lue (annexe
« quebec-sources-2026-12-08 ») : art. 173 du C.p.c. (six mois ; un an en matière familiale) et art. 2925 du C.c.Q. (trois ans). Aucun délai
générique, aucun délai déduit.

Choix du moteur (``moteur``) : il suit le droit du dossier (``juridiction56120.droit``) et son profil territorial (``profil56120`` : droits
applicables cochés, province de la juridiction), JAMAIS la langue des actes ni l'adresse du client ou du cabinet. Un dossier de droit français
garde le moteur français existant (``deadlines450`` / ``delais5689``), inchangé ; ``garde_francaise`` refuse ce moteur pour tout autre dossier.
Common law (Ontario, autres provinces) : aucun profil pris en charge, aucune règle appliquée d'office.

Calcul (``calculer``) : art. 83 C.p.c. (jour de départ non compté ; mois : même quantième, à défaut dernier jour du mois ; échéance à 24 h ;
samedi ou jour férié : report au premier jour ouvrable suivant) ; jours fériés de l'art. 82 C.p.c. et de l'art. 61 de la Loi d'interprétation
(dont Pâques calculée, 24 juin, 1er juillet ou 2 juillet, 26 décembre et 2 janvier). Les périodes où les tribunaux ne sont pas tenus de siéger
ne suspendent PAS les délais : aucune prolongation n'en est déduite. Points non établis (Journée nationale des patriotes, jour férié tombant
un dimanche, jours fixés par décret) : l'échéance qui y tombe reste « à vérifier ».

États : ``a_verifier`` (donnée manquante, règle sans source qualifiée, droit non confirmé, point non établi : date éventuelle seulement
indicative), ``calculee`` (règle qualifiée ou ordonnance avec sa pièce : à confirmer par l'avocat), ``confirmee`` (acte d'un avocat, calcul
refait au moment de la décision), ``hors_periode`` (la période de la règle ne couvre pas la date : aucune date), ``remplacee``. Une règle non
qualifiée ou hors période ne produit JAMAIS une date confirmée.

Ordonnances du dossier (protocole de l'instance, jugement, autre ordonnance) : elles PRIMENT sur la règle du même objet ; une date fixée par le
tribunal n'est pas reportée (un jour non juridique est signalé) ; sans pièce au dossier, l'échéance reste « à vérifier ». Une ordonnance
n'est jamais supprimée : elle est retirée (motif, auteur, date), journalisée.

Tables additives ``delais_qc56120_ordonnances`` et ``delais_qc56120_echeances`` (déclarées à l'export). Écritures : clé d'idempotence, version
attendue, journal d'audit. Tout fonctionne IA en pause (aucun appel au modèle).
"""
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone as _tz
import json
from pathlib import Path
import re
import uuid

from .common import Stop

DATA = Path(__file__).with_name('data') / 'regles_delais_caqc56120.json'
TERRITOIRE = 'CA-QC'
STATUTS = {'a_verifier': 'À vérifier', 'calculee': 'Calculée — à confirmer par l’avocat', 'confirmee': 'Confirmée par l’avocat',
           'hors_periode': 'Hors période : aucune date', 'non_applicable': 'Règle non applicable à ce dossier', 'remplacee': 'Remplacée'}
TYPES_ORDONNANCE = {'protocole': 'Protocole de l’instance', 'jugement': 'Jugement', 'ordonnance': 'Autre ordonnance du tribunal'}
MODES = {'date': 'Date fixée par le tribunal', 'delai': 'Délai fixé par le tribunal'}
UNITES = {'jours': 'jours', 'mois': 'mois'}
JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
VALIDEURS = ('administrateur', 'avocat')
ROLES = ('administrateur', 'avocat', 'assistant')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')

SCHEMA = '''
CREATE TABLE IF NOT EXISTS delais_qc56120_ordonnances(id TEXT PRIMARY KEY, matter TEXT NOT NULL, cle TEXT NOT NULL, type TEXT NOT NULL, objet TEXT NOT NULL,
  libelle TEXT NOT NULL DEFAULT '', date_ordonnance TEXT NOT NULL, mode TEXT NOT NULL, date_fixee TEXT NOT NULL DEFAULT '', nombre INTEGER NOT NULL DEFAULT 0,
  unite TEXT NOT NULL DEFAULT '', date_depart TEXT NOT NULL DEFAULT '', piece TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', auteur TEXT NOT NULL,
  cree_le TEXT NOT NULL, actif INTEGER NOT NULL DEFAULT 1, retire_par TEXT NOT NULL DEFAULT '', retire_le TEXT NOT NULL DEFAULT '',
  motif_retrait TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1, UNIQUE(matter, cle));
CREATE INDEX IF NOT EXISTS delais_qc56120_ordonnances_m ON delais_qc56120_ordonnances(matter, actif);
CREATE TABLE IF NOT EXISTS delais_qc56120_echeances(id TEXT PRIMARY KEY, matter TEXT NOT NULL, cle TEXT NOT NULL, regle_id TEXT NOT NULL DEFAULT '',
  regle_version INTEGER NOT NULL DEFAULT 0, ordonnance_id TEXT NOT NULL DEFAULT '', objet TEXT NOT NULL DEFAULT '', date_evenement TEXT NOT NULL DEFAULT '',
  calcul_json TEXT NOT NULL DEFAULT '{}', date_calculee TEXT NOT NULL DEFAULT '', statut TEXT NOT NULL, auteur TEXT NOT NULL, cree_le TEXT NOT NULL,
  confirme_par TEXT NOT NULL DEFAULT '', confirme_le TEXT NOT NULL DEFAULT '', remplace TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '',
  revision INTEGER NOT NULL DEFAULT 1, UNIQUE(matter, cle));
CREATE INDEX IF NOT EXISTS delais_qc56120_echeances_m ON delais_qc56120_echeances(matter, statut);
'''
EXPORT = (('procedure', 'ordonnances_du_dossier_quebec', 'delais_qc56120_ordonnances', 'desk.sqlite3', 'matter'),
          ('procedure', 'echeances_quebec', 'delais_qc56120_echeances', 'desk.sqlite3', 'matter'))

MESSAGES = {
    'moteur_francais': 'Ce dossier relève du droit français : ses délais se calculent avec le moteur français (onglet Contentieux › Délais).',
    'common_law_non_prise_en_charge': 'Common law d’une autre province : aucun profil n’est encore pris en charge ; aucune règle québécoise ni française '
                                      'ne s’applique d’office. Calculez ce délai à la main.',
    'droit_quebecois_non_coche': 'Les droits cochés pour ce dossier ne comprennent pas le droit québécois : aucune règle québécoise ne s’applique d’office.',
    'droits_incoherents': 'Le droit principal du dossier et les droits cochés ne concordent pas : réglez-les dans l’onglet Juridiction avant tout calcul.',
    'droit_a_preciser': 'La juridiction siège hors du Québec et le droit du dossier n’est pas indiqué : précisez les droits applicables avant tout calcul.',
    'juridiction_hors_quebec': 'La juridiction siège hors du Québec : le Code de procédure civile du Québec ne s’applique pas à ce dossier.',
    'dossier_sans_juridiction': 'Dossier de conseil sans juridiction : cette règle de procédure ne s’applique pas.',
    'regle_autre_matiere': 'Cette règle vise une autre matière que celle du dossier : choisissez la règle de la matière du dossier.',
    'regle_inconnue': 'Règle de délai inconnue du registre québécois.',
    'regles_francaises_non_applicables': 'Ce dossier ne relève pas du droit français : les règles de délai françaises ne s’y appliquent pas. Utilisez les '
                                         'délais du profil du dossier (onglet Juridiction).',
    'ordonnance_invalide': 'Ordonnance incomplète : indiquez son type, sa date, ce qu’elle fixe (date ou délai) et la pièce du dossier.',
    'ordonnance_introuvable': 'Ordonnance introuvable dans ce dossier.',
    'ordonnance_deja_retiree': 'Cette ordonnance a déjà été retirée.',
    'motif_obligatoire': 'Indiquez un motif (trois caractères au moins).',
    'echeance_introuvable': 'Échéance introuvable dans ce dossier.',
    'confirmation_impossible': 'Cette date ne peut pas être confirmée : elle reste « à vérifier » (règle sans source qualifiée, période non couverte, '
                               'donnée manquante ou point non établi).',
    'recalcul_different': 'Le calcul refait aujourd’hui ne donne plus la même date (règle, ordonnance ou profil modifiés) : recalculez avant de confirmer.',
    'validation_avocat_requise': 'Seul un avocat ou un administrateur confirme une date.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'version_perimee': 'Cette échéance a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'cle_reutilisee': 'Cette demande a déjà servi pour un autre contenu : rechargez la page.',
    'date_invalide': 'Date attendue au format AAAA-MM-JJ.',
}

_PRETS = set()
_CACHE = {}


# ------------------------------------------------------------------------------------------------ schéma et registre
def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


def ressource():
    if 'data' not in _CACHE:
        _CACHE['data'] = json.loads(DATA.read_text(encoding='utf-8'))
    return _CACHE['data']


def regle(rule_id):
    return next((r for r in ressource()['regles'] if r['id'] == str(rule_id or '')), None)


def regles_publiques():
    """Registre lisible : chaque règle avec sa source, sa période et son statut de qualification."""
    data = ressource()
    return {'version': data['version'], 'territoire': data['territoire'], 'verifie_le': data['verifie_le'], 'avertissement': data['avertissement'],
            'relecture': data['relecture'], 'computation': data['computation'], 'feries': data['feries'], 'evenements': data['evenements'],
            'objets': data['objets'],
            'regles': [{k: r[k] for k in ('id', 'version', 'libelle', 'territoire', 'tribunal', 'matiere', 'objet', 'evenement', 'duree', 'conditions',
                                          'exceptions', 'rigueur', 'sources', 'periode', 'qualifiee', 'motif_non_qualifiee')}
                       | {'evenement_libelle': data['evenements'].get(r['evenement'], r['evenement'])} for r in data['regles']]}


# ------------------------------------------------------------------------------------------------ jours fériés et computation (art. 82 et 83 C.p.c.)
def date_longue(d):
    return '%s %d %s %d' % (JOURS[d.weekday()], d.day, MOIS[d.month - 1], d.year)


def _lundi(annee, mois, rang):
    d = date(annee, mois, 1)
    d += timedelta(days=(0 - d.weekday()) % 7)
    return d + timedelta(days=7 * (rang - 1))


def _lundi_avant_25_mai(annee):
    d = date(annee, 5, 24)
    return d - timedelta(days=d.weekday())


def feries(annee):
    """Jours fériés ÉTABLIS pour les délais de procédure civile du Québec (art. 82 C.p.c., art. 61 de la Loi d'interprétation), hors
    dimanches (toujours fériés). Le jour fixé pour l'anniversaire du Souverain et les jours fixés par décret n'y figurent pas (voir
    ``jours_a_verifier``)."""
    from .deadlines450 import easter
    paques = easter(annee)
    juillet = date(annee, 7, 1)
    out = {date(annee, 1, 1): 'Jour de l’an', date(annee, 1, 2): '2 janvier (C.p.c., art. 82)',
           paques - timedelta(days=2): 'Vendredi saint', paques + timedelta(days=1): 'Lundi de Pâques',
           date(annee, 6, 24): 'Fête nationale (24 juin)',
           (juillet + timedelta(days=1)) if juillet.weekday() == 6 else juillet: '1er juillet' + (' (reporté au 2, le 1er étant un dimanche)'
                                                                                                   if juillet.weekday() == 6 else ''),
           _lundi(annee, 9, 1): 'Fête du Travail (premier lundi de septembre)', _lundi(annee, 10, 2): 'Deuxième lundi d’octobre',
           date(annee, 12, 25): 'Noël', date(annee, 12, 26): '26 décembre (C.p.c., art. 82)'}
    return out


def feries_du_cabinet(desk, annee):
    """Jours fériés du droit du CABINET pour l'agenda (« Placer mes tâches », créneaux) : Québec (``feries``) ou France (``deadlines450``).
    Ne lève jamais : en cas de panne, jours fériés français (comportement d'avant)."""
    from .deadlines450 import holidays
    try:
        from .juridiction56120 import droit_cabinet
        if droit_cabinet(desk) == TERRITOIRE:
            return feries(annee)
    except Exception:   # noqa: BLE001
        pass
    return holidays(annee)


def jours_a_verifier(annee):
    """Jours dont le statut pour les délais n'est pas établi : une échéance qui y tombe reste « à vérifier » (aucun report supposé)."""
    out = {_lundi_avant_25_mai(annee): 'Journée nationale des patriotes : statut de jour férié pour les délais du C.p.c. non établi (anniversaire '
                                       'du Souverain ou décret, Loi d’interprétation, art. 61) — à vérifier.'}
    for jour, nom in ((date(annee, 6, 24), 'la fête nationale'), (date(annee, 12, 25), 'Noël'), (date(annee, 1, 1), 'le jour de l’an')):
        if jour.weekday() == 6:
            lundi = jour + timedelta(days=1)
            if lundi not in feries(annee):
                out[lundi] = ('Lendemain de %s tombé un dimanche : aucun report n’est appliqué (règle du jour férié tombant un dimanche non établie '
                              'pour les délais) — à vérifier.' % nom)
    return out


def non_juridique(d):
    """Motif pour lequel ``d`` n'est pas un jour juridique (samedi, dimanche, jour férié établi), sinon ``''``."""
    if d.weekday() == 5:
        return 'samedi'
    if d.weekday() == 6:
        return 'dimanche'
    return feries(d.year).get(d, '')


def ajouter_mois(d, n):
    index = d.year * 12 + (d.month - 1) + n
    annee, mois = divmod(index, 12)
    mois += 1
    return date(annee, mois, min(d.day, monthrange(annee, mois)[1]))


def _periode_sans_seance(d):
    return (date(d.year, 6, 30) <= d <= date(d.year, 9, 1)) or d >= date(d.year, 12, 20) or d <= date(d.year, 1, 7)


def computation(depart, nombre, unite):
    """Fonction pure (art. 83 C.p.c.) : ``{'date', 'brute', 'etapes', 'points_a_verifier', 'notes'}``. ``depart`` : date de l'acte, de
    l'événement, de la décision ou de la notification qui fait courir le délai (jamais déduite)."""
    if unite not in UNITES:
        raise Stop('ordonnance_invalide')
    etapes = ['Événement qui fait courir le délai : %s.' % date_longue(depart)]
    if unite == 'mois':
        brute = ajouter_mois(depart, nombre)
        etapes.append('+ %d mois : le délai expire le jour du dernier mois qui porte le même quantième%s : %s (C.p.c., art. 83).' % (
            nombre, '' if brute.day == depart.day else ', à défaut le dernier jour du mois', date_longue(brute)))
    else:
        brute = depart + timedelta(days=nombre)
        etapes.append('Le jour de départ n’est pas compté, celui de l’échéance l’est : + %d jours = %s (C.p.c., art. 83).' % (nombre, date_longue(brute)))
    echeance, motif = brute, ''
    while True:
        pourquoi = non_juridique(echeance)
        if not pourquoi:
            break
        motif = motif or pourquoi
        echeance += timedelta(days=1)
    if echeance != brute:
        etapes.append('%s tombe un jour non juridique (%s) : report au premier jour ouvrable suivant, %s (C.p.c., art. 83).' % (
            date_longue(brute), motif, date_longue(echeance)))
    etapes.append('Le délai expire à 24 h le %s.' % date_longue(echeance))
    points = []
    douteux = jours_a_verifier(echeance.year)
    if echeance in douteux:
        points.append(douteux[echeance])
    notes = []
    if _periode_sans_seance(echeance) or _periode_sans_seance(brute):
        notes.append('Les tribunaux ne sont pas tenus de siéger du 30 juin au 1er septembre ni du 20 décembre au 7 janvier, mais les délais ne sont '
                     'pas suspendus (C.p.c., art. 82) : aucune prolongation n’est appliquée.')
    return {'date': echeance.isoformat(), 'brute': brute.isoformat(), 'etapes': etapes, 'points_a_verifier': points, 'notes': notes}


# ------------------------------------------------------------------------------------------------ choix du moteur (profil du dossier)
def moteur(desk, matter_id):
    """``{'moteur': 'FR'|'CA-QC'|'aucun', 'code', 'confirme', 'droit'}`` : moteur de délais du dossier, d'après son droit et son profil
    territorial (droits cochés, province de la juridiction). La langue, l'adresse et le code postal ne sont JAMAIS lus."""
    from . import juridiction56120 as J, profil56120 as P
    droit = J.droit(desk, matter_id)
    explicite = J.droit_dossier(desk, matter_id)
    p = P.profil_dossier(desk, matter_id) if matter_id else dict(P.VIDE_DOSSIER)
    droits = list(p.get('droits') or [])
    if any(d in P.COMMON_LAW for d in droits) and 'CA-QC' not in droits:
        return {'moteur': 'aucun', 'code': 'common_law_non_prise_en_charge', 'confirme': False, 'droit': droit}
    if droit == 'FR':
        if droits and 'FR' not in droits:
            return {'moteur': 'aucun', 'code': 'droits_incoherents', 'confirme': False, 'droit': droit}
        return {'moteur': 'FR', 'code': 'moteur_francais', 'confirme': bool(explicite or 'FR' in droits), 'droit': droit}
    if droit == TERRITOIRE:
        if droits and 'CA-QC' not in droits:
            return {'moteur': 'aucun', 'code': 'droit_quebecois_non_coche', 'confirme': False, 'droit': droit}
        if not droits and not explicite and p.get('territoire') and p['territoire'] != 'QC':
            return {'moteur': 'aucun', 'code': 'droit_a_preciser', 'confirme': False, 'droit': droit}
        return {'moteur': TERRITOIRE, 'code': '', 'confirme': bool(explicite or 'CA-QC' in droits), 'droit': droit}
    return {'moteur': 'aucun', 'code': 'droit_a_preciser', 'confirme': False, 'droit': droit}


def garde_francaise(desk, matter_id):
    """Refuse le moteur de délais français pour un dossier qui ne relève pas du droit français (erreur de transposition, § 15.12)."""
    if not matter_id:
        return
    try:
        m = moteur(desk, matter_id)
    except Exception:   # noqa: BLE001 — profil illisible : la garde ne bloque pas un dossier français (comportement d'avant)
        return
    if m['moteur'] != 'FR':
        raise Stop('regles_francaises_non_applicables')


def regles_applicables(desk, matter_id):
    """Règles du registre québécois avec leur applicabilité au dossier (aucune pour un dossier qui n'est pas du moteur québécois)."""
    m = moteur(desk, matter_id)
    if m['moteur'] != TERRITOIRE:
        return []
    from . import profil56120 as P
    p = P.profil_dossier(desk, matter_id)
    out = []
    for r in ressource()['regles']:
        ok, code = _applicable(r, p)
        out.append({'id': r['id'], 'libelle': r['libelle'], 'qualifiee': r['qualifiee'], 'motif_non_qualifiee': r['motif_non_qualifiee'],
                    'sources': [s['reference'] for s in r['sources']], 'periode': r['periode'], 'applicable': ok, 'motif': MESSAGES.get(code, code) if code else ''})
    return out


def _procedurale(r):
    return r['objet'] != 'prescription'


def _applicable(r, p):
    """(applicable ou à préciser, code de refus) d'une règle pour le profil du dossier. Aucune lecture de la langue ni de l'adresse."""
    if _procedurale(r):
        if p.get('sans_juridiction'):
            return False, 'dossier_sans_juridiction'
        if p.get('territoire') and p['territoire'] != 'QC':
            return False, 'juridiction_hors_quebec'
    for c in r['conditions']:
        valeur = str(p.get(c['champ']) or '')
        if not valeur:
            continue
        if ('egal' in c and valeur != c['egal']) or ('different' in c and valeur == c['different']):
            return False, 'regle_autre_matiere'
    return True, ''


# ------------------------------------------------------------------------------------------------ calcul pour un dossier
def _jour(valeur, obligatoire=False):
    t = str(valeur or '').strip()
    if not t:
        if obligatoire:
            raise Stop('date_invalide')
        return None
    try:
        return date.fromisoformat(t[:10])
    except ValueError:
        raise Stop('date_invalide') from None


def ordonnances(desk, matter_id, toutes=False):
    ensure_schema(desk)
    sql = 'SELECT * FROM delais_qc56120_ordonnances WHERE matter=?' + ('' if toutes else ' AND actif=1') + ' ORDER BY date_ordonnance DESC, cree_le DESC'
    return [dict(r) for r in desk.db.execute(sql, (str(matter_id),))]


def _depuis_ordonnance(o, date_evenement):
    """Échéance fixée par une ordonnance du dossier : elle prime sur la règle. Date fixée : aucun report ; délai : art. 83."""
    lib = '%s du %s%s' % (TYPES_ORDONNANCE.get(o['type'], o['type']), date_longue(date.fromisoformat(o['date_ordonnance'])),
                          (' (%s)' % o['reference']) if o['reference'] else '')
    etapes = ['Ordonnance propre au dossier : %s. Elle prime sur la règle générale.' % lib]
    motifs = []
    if o['mode'] == 'date':
        d = date.fromisoformat(o['date_fixee'])
        etapes.append('Date fixée par le tribunal : %s (aucun report appliqué à une date fixée).' % date_longue(d))
        if non_juridique(d):
            motifs.append('La date fixée tombe un jour non juridique (%s) : à vérifier dans l’ordonnance.' % non_juridique(d))
        res = {'date': d.isoformat(), 'etapes': etapes, 'points_a_verifier': [], 'notes': []}
    else:
        depart = _jour(o['date_depart']) or date_evenement
        if depart is None:
            return {'date': '', 'etapes': etapes, 'points_a_verifier': [], 'notes': [], 'questions': ['Date de départ du délai fixé par l’ordonnance ?']}
        res = computation(depart, int(o['nombre']), o['unite'])
        res['etapes'] = etapes + ['Délai fixé par le tribunal : %d %s.' % (int(o['nombre']), UNITES[o['unite']])] + res['etapes']
    if not o['piece']:
        motifs.append('Ordonnance sans pièce au dossier : la date reste à vérifier.')
    res['motifs'] = motifs + list(res.get('points_a_verifier') or [])
    res['source'] = lib
    return res


def calculer(desk, matter_id, rule_id='', date_evenement='', ordonnance_id=''):
    """Calcul (lecture seule) : ``{'etat', 'date', 'indicative', 'etapes', 'motifs', 'questions', 'sources', 'origine', ...}``. Une règle non
    qualifiée, un droit non confirmé ou un point non établi donnent « à vérifier » (date seulement indicative) ; hors période : aucune date."""
    from . import profil56120 as P
    m = moteur(desk, matter_id)
    base = {'etat': 'non_applicable', 'date': '', 'indicative': False, 'etapes': [], 'motifs': [], 'questions': [], 'sources': [], 'notes': [],
            'origine': '', 'regle': None, 'ordonnance': '', 'exceptions': [], 'code': ''}
    if m['moteur'] != TERRITOIRE:
        return {**base, 'code': m['code'], 'motifs': [MESSAGES[m['code']]]}
    p = P.profil_dossier(desk, matter_id)
    try:
        depart = _jour(date_evenement)
    except Stop:
        return {**base, 'etat': 'a_verifier', 'questions': ['Date de l’événement au format AAAA-MM-JJ ?']}
    ords = ordonnances(desk, matter_id)
    if ordonnance_id:
        o = next((x for x in ords if x['id'] == ordonnance_id), None)
        if not o:
            raise Stop('ordonnance_introuvable')
        r = None
    else:
        r = regle(rule_id)
        if not r:
            return {**base, 'etat': 'a_verifier', 'code': 'regle_inconnue', 'motifs': [MESSAGES['regle_inconnue'] + ' Aucune date : à calculer et vérifier à la main.']}
        ok, code = _applicable(r, p)
        if not ok:
            return {**base, 'code': code, 'motifs': [MESSAGES[code]], 'regle': {'id': r['id'], 'version': r['version'], 'libelle': r['libelle']}}
        o = next((x for x in ords if x['objet'] == r['objet']), None)
    questions, motifs = [], []
    if not m['confirme']:
        motifs.append('Droit du dossier non confirmé (droit du cabinet par défaut) : confirmez-le dans le profil territorial du dossier.')
    if r:
        if _procedurale(r) and not p.get('territoire') and not p.get('sans_juridiction'):
            questions.append('Dans quelle province ou quel pays siège la juridiction ?')
        for c in r['conditions']:
            if not str(p.get(c['champ']) or ''):
                questions.append(c['question'])
    res = {**base, 'regle': {'id': r['id'], 'version': r['version'], 'libelle': r['libelle']} if r else None,
           'exceptions': list(r['exceptions']) if r else [], 'rigueur': bool(r and r['rigueur'])}
    if o:   # l'ordonnance du dossier prime sur la règle du même objet
        calc = _depuis_ordonnance(o, depart)
        questions += calc.get('questions', [])
        motifs += calc.get('motifs', [])
        res.update(origine='ordonnance', ordonnance=o['id'], sources=[calc['source']] + ([s['reference'] for s in r['sources']] if r else []),
                   etapes=calc['etapes'], notes=calc.get('notes', []), date=calc['date'])
    else:
        if depart is None:
            questions.append('Date de l’événement : %s ?' % ressource()['evenements'].get(r['evenement'], r['evenement']))
        res['sources'] = [s['reference'] for s in r['sources']] + [s['reference'] for s in ressource()['computation']['sources']]
        res['origine'] = 'regle'
        if depart is not None:
            debut, fin = _jour(r['periode'].get('debut')), _jour(r['periode'].get('fin'))
            if (debut and depart < debut) or (fin and depart > fin):
                return {**res, 'etat': 'hors_periode', 'date': '', 'questions': questions,
                        'motifs': motifs + ['La période d’application de la règle (%s → %s) ne couvre pas la date de l’événement (%s) : aucune date.' % (
                            r['periode'].get('debut') or '…', r['periode'].get('fin') or 'en vigueur', depart.isoformat())]}
            calc = computation(depart, int(r['duree']['nombre']), r['duree']['unite'])
            res.update(date=calc['date'], etapes=calc['etapes'], notes=calc['notes'])
            motifs += calc['points_a_verifier']
        if not r['qualifiee']:
            motifs.append('Règle sans source qualifiée pour ce calcul : ' + r['motif_non_qualifiee'])
    if questions:
        return {**res, 'etat': 'a_verifier', 'date': '', 'indicative': False, 'questions': questions, 'motifs': motifs}
    if motifs:
        return {**res, 'etat': 'a_verifier', 'indicative': bool(res['date']), 'motifs': motifs}
    return {**res, 'etat': 'calculee' if res['date'] else 'a_verifier', 'motifs': motifs}


# ------------------------------------------------------------------------------------------------ écritures
def _maintenant():
    return datetime.now(_tz.utc).isoformat(timespec='seconds')


def _acteur(acteur):
    from .acces5697 import acteur_de
    return acteur_de(acteur)


def _dossier(desk, a, matter_id):
    from .juridiction56120 import _acces_dossier
    return _acces_dossier(desk, a.compte, a.role, matter_id)


def _texte(v, maxi):
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()[:maxi]


def _cle(data):
    cle = str(data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('cle_requise')
    return cle


def ajouter_ordonnance(desk, acteur, matter_id, data):
    """Inscrit une ordonnance propre au dossier (protocole de l'instance, jugement, autre ordonnance) : elle primera sur la règle du même objet."""
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    cle = _cle(data)
    row = desk.db.execute('SELECT * FROM delais_qc56120_ordonnances WHERE matter=? AND cle=?', (mid, cle)).fetchone()
    if row:
        return {'ordonnance': dict(row), 'rejoue': True, 'message': 'Ordonnance déjà inscrite.'}
    type_, objet, mode = str(data.get('type') or ''), str(data.get('objet') or ''), str(data.get('mode') or '')
    if type_ not in TYPES_ORDONNANCE or objet not in list(ressource()['objets']) + ['autre'] or mode not in MODES:
        raise Stop('ordonnance_invalide')
    jour = _jour(data.get('date_ordonnance'), True)
    date_fixee, nombre, unite, depart = '', 0, '', ''
    if mode == 'date':
        date_fixee = _jour(data.get('date_fixee'), True).isoformat()
    else:
        unite = str(data.get('unite') or '')
        try:
            nombre = int(data.get('nombre'))
        except (TypeError, ValueError):
            raise Stop('ordonnance_invalide') from None
        if unite not in UNITES or not 1 <= nombre <= (3650 if unite == 'jours' else 120):
            raise Stop('ordonnance_invalide')
        d = _jour(data.get('date_depart'))
        depart = d.isoformat() if d else ''
    ident = 'oq-' + uuid.uuid4().hex[:20]
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('INSERT INTO delais_qc56120_ordonnances(id,matter,cle,type,objet,libelle,date_ordonnance,mode,date_fixee,nombre,unite,date_depart,piece,'
                    'reference,auteur,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, mid, cle, type_, objet, _texte(data.get('libelle'), 200), jour.isoformat(), mode, date_fixee, nombre, unite, depart,
                     _texte(data.get('piece'), 400), _texte(data.get('reference'), 200), a.compte, _maintenant()))
    desk.db.commit()
    desk.audit('delais_qc56120_ordonnance', {'matter': mid, 'ordonnance': ident, 'type': type_, 'objet': objet, 'mode': mode, 'owner': a.compte})
    o = dict(desk.db.execute('SELECT * FROM delais_qc56120_ordonnances WHERE id=?', (ident,)).fetchone())
    return {'ordonnance': o, 'rejoue': False, 'message': '%s inscrit : il prime sur la règle générale du même objet.' % TYPES_ORDONNANCE[type_]}


def retirer_ordonnance(desk, acteur, matter_id, data):
    """Retire une ordonnance (jamais supprimée) : motif obligatoire, journalisé. Les échéances calculées avec elle restent lisibles."""
    a = _acteur(acteur)
    if a.role not in VALIDEURS:
        raise Stop('validation_avocat_requise')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    row = desk.db.execute('SELECT * FROM delais_qc56120_ordonnances WHERE id=? AND matter=?', (str(data.get('id') or ''), mid)).fetchone()
    if not row:
        raise Stop('ordonnance_introuvable')
    if not row['actif']:
        raise Stop('ordonnance_deja_retiree')
    motif = _texte(data.get('motif'), 500)
    if len(motif) < 3:
        raise Stop('motif_obligatoire')
    if str(data.get('version', row['revision'])) != str(row['revision']):
        raise Stop('version_perimee')
    desk.db.execute('UPDATE delais_qc56120_ordonnances SET actif=0, retire_par=?, retire_le=?, motif_retrait=?, revision=revision+1 WHERE id=?',
                    (a.compte, _maintenant(), motif, row['id']))
    desk.db.commit()
    desk.audit('delais_qc56120_ordonnance_retiree', {'matter': mid, 'ordonnance': row['id'], 'motif': motif, 'owner': a.compte})
    return {'id': row['id'], 'message': 'Ordonnance retirée (motif conservé). Les échéances déjà calculées restent lisibles.'}


def _vue(row):
    out = dict(row)
    out['calcul'] = json.loads(row['calcul_json'] or '{}')
    out.pop('calcul_json', None)
    out['statut_libelle'] = STATUTS.get(row['statut'], row['statut'])
    out['confirmee'] = row['statut'] == 'confirmee'
    if row['date_calculee']:
        out['date_libelle'] = date_longue(date.fromisoformat(row['date_calculee']))
    return out


def enregistrer(desk, acteur, matter_id, data):
    """Calcule et inscrit une échéance (jamais « confirmée » ici). Une échéance active du même objet est remplacée (ligne conservée, journalisée)."""
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    cle = _cle(data)
    rule_id, ordonnance_id = str(data.get('regle') or ''), str(data.get('ordonnance') or '')
    date_ev = str(data.get('date_evenement') or '')[:10]
    row = desk.db.execute('SELECT * FROM delais_qc56120_echeances WHERE matter=? AND cle=?', (mid, cle)).fetchone()
    if row:
        if (row['regle_id'], row['ordonnance_id'], row['date_evenement']) != (rule_id, ordonnance_id, date_ev):
            raise Stop('cle_reutilisee')
        return {**_vue(row), 'rejoue': True}
    res = calculer(desk, mid, rule_id, date_ev, ordonnance_id)
    if res['etat'] == 'non_applicable':
        raise Stop(res['code'] or 'regle_inconnue')
    objet = (regle(rule_id) or {}).get('objet') or next((o['objet'] for o in ordonnances(desk, mid) if o['id'] == ordonnance_id), '')
    from .pause5629 import checkpoint
    checkpoint(desk)
    ident, quand = 'eq-' + uuid.uuid4().hex[:20], _maintenant()
    anciens = [dict(x) for x in desk.db.execute("SELECT id FROM delais_qc56120_echeances WHERE matter=? AND objet=? AND statut NOT IN ('remplacee') AND objet<>''",
                                                 (mid, objet))] if objet and objet != 'autre' else []
    desk.db.execute('INSERT INTO delais_qc56120_echeances(id,matter,cle,regle_id,regle_version,ordonnance_id,objet,date_evenement,calcul_json,date_calculee,statut,'
                    'auteur,cree_le,remplace) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, mid, cle, rule_id if res['regle'] else '', (res['regle'] or {}).get('version', 0), res['ordonnance'], objet, date_ev,
                     json.dumps(res, ensure_ascii=False), res['date'], res['etat'], a.compte, quand, anciens[0]['id'] if anciens else ''))
    for x in anciens:
        desk.db.execute("UPDATE delais_qc56120_echeances SET statut='remplacee', revision=revision+1 WHERE id=?", (x['id'],))
    desk.db.commit()
    desk.audit('delais_qc56120_echeance', {'matter': mid, 'echeance': ident, 'regle': rule_id, 'ordonnance': res['ordonnance'], 'statut': res['etat'],
                                           'date': res['date'], 'remplace': [x['id'] for x in anciens], 'owner': a.compte})
    return {**_vue(desk.db.execute('SELECT * FROM delais_qc56120_echeances WHERE id=?', (ident,)).fetchone()), 'rejoue': False}


def confirmer(desk, acteur, matter_id, data):
    """Acte d'un avocat : seule une échéance « calculée » (règle qualifiée dans sa période, ou ordonnance avec pièce) se confirme ; le calcul est
    refait au moment de la décision. Une date « à vérifier » ne se confirme jamais."""
    a = _acteur(acteur)
    if a.role not in VALIDEURS:
        raise Stop('validation_avocat_requise')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    row = desk.db.execute('SELECT * FROM delais_qc56120_echeances WHERE id=? AND matter=?', (str(data.get('id') or ''), mid)).fetchone()
    if not row:
        raise Stop('echeance_introuvable')
    if str(data.get('version', row['revision'])) != str(row['revision']):
        raise Stop('version_perimee')
    if row['statut'] != 'calculee' or not row['date_calculee']:
        raise Stop('confirmation_impossible')
    refait = calculer(desk, mid, row['regle_id'], row['date_evenement'], row['ordonnance_id'] if not row['regle_id'] else '')
    if refait['etat'] != 'calculee' or refait['date'] != row['date_calculee']:
        raise Stop('recalcul_different')
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute("UPDATE delais_qc56120_echeances SET statut='confirmee', confirme_par=?, confirme_le=?, revision=revision+1 WHERE id=?",
                    (a.compte, _maintenant(), row['id']))
    desk.db.commit()
    desk.audit('delais_qc56120_confirmee', {'matter': mid, 'echeance': row['id'], 'date': row['date_calculee'], 'owner': a.compte})
    return {**_vue(desk.db.execute('SELECT * FROM delais_qc56120_echeances WHERE id=?', (row['id'],)).fetchone()),
            'message': 'Date confirmée par %s. L’inscription à l’agenda reste une action distincte.' % a.compte}


def liste(desk, matter_id, toutes=False):
    ensure_schema(desk)
    sql = 'SELECT * FROM delais_qc56120_echeances WHERE matter=?' + ('' if toutes else " AND statut<>'remplacee'") + ' ORDER BY cree_le DESC LIMIT 100'
    return [_vue(r) for r in desk.db.execute(sql, (str(matter_id),))]


# ------------------------------------------------------------------------------------------------ assistant (§ 15.9)
def contexte_ia(desk, matter_id):
    """Règles applicables du dossier pour le contexte de l'assistant : sources APPLICABLES (registre du territoire du dossier) séparées des
    sources COMPARATIVES (jamais appliquées). ``None`` pour un dossier du moteur français (rien ne change pour lui)."""
    m = moteur(desk, matter_id)
    if m['moteur'] == 'FR':
        return None
    if m['moteur'] != TERRITOIRE:
        return {'moteur': 'aucun', 'regles_applicables': [], 'sources_applicables': [], 'sources_comparatives': ['Droit français (comparaison seulement)'],
                'question': MESSAGES[m['code']] + ' Demandez à l’avocat le droit applicable avant toute analyse ; ne transposez aucune règle française.'}
    regles = regles_applicables(desk, matter_id)
    return {'moteur': TERRITOIRE, 'droit_confirme': m['confirme'],
            'regles_applicables': [{'id': r['id'], 'libelle': r['libelle'], 'sources': r['sources'], 'qualifiee': r['qualifiee'],
                                    'applicable': r['applicable']} for r in regles if r['applicable']],
            'ordonnances_du_dossier': [{'type': TYPES_ORDONNANCE.get(o['type'], o['type']), 'date': o['date_ordonnance'], 'objet': o['objet'],
                                        'avec_piece': bool(o['piece'])} for o in ordonnances(desk, matter_id)],
            'sources_applicables': sorted({s for r in regles if r['applicable'] for s in r['sources']}
                                          | {s['reference'] for s in ressource()['computation']['sources']}),
            'sources_comparatives': ['Droit français (Code de procédure civile français, Code civil français) : comparaison seulement, jamais appliqué'],
            'question': '' if m['confirme'] else 'Le droit du dossier n’est pas confirmé : demandez à l’avocat de le confirmer avant de conclure.'}

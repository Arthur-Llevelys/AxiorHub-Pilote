"""5.6.120 (lot QA2, cahier Québec § 15.1 et § 15.2) : profil du cabinet, distinct du droit du dossier, et profil territorial du dossier.

Complète le socle ``juridiction56120`` (lot QA) sans le doubler : le code de profil (``FR``, ``CA-QC``) et le droit principal du dossier restent
dans ``juridiction56120`` ; ce module porte les autres champs, séparés, que l'avocat remplit lui-même. **Rien n'est déduit de la langue, de
l'adresse, du code postal ni du droit du cabinet** : un champ manquant est DEMANDÉ (à l'écran et par l'assistant, ``manquants_dossier`` et
``consigne_assistant``), jamais rempli d'office.

Profil du cabinet (Paramètres › Cabinet, sous « Droit applicable » ; administrateur ; journalisé) — réglage ``profil56120:cabinet`` :
province ou territoire d'exercice (champ distinct du code ``CA-QC``), ordre professionnel et numéro de membre de chaque avocat (texte libre,
aucun contrôle de format français), langues de travail, devise et format des montants (``fr-CA``, ``en-CA``), inscriptions fiscales (TPS,
TVQ, TVH : numéros saisis, aucun calcul), règles professionnelles et documentaires applicables, identifiants du cabinet (NEQ, NE fédéral,
Corporations Canada… avec leur organisme d'origine), coordonnées bancaires canadiennes (transit, institution, compte : **aucun IBAN
exigé**), bureaux avec leur fuseau (``fuseau_bureau``).

Profil territorial du dossier (fiche du dossier, onglet Juridiction ; avocat ou administrateur ; journalisé) — table additive
``profil56120_dossiers`` : droits applicables (plusieurs : provincial + fédéral…), juridiction, province ou pays de la juridiction, district
judiciaire, matière, type de procédure (terme repris tel quel, jamais renommé), langue des actes, langue des échanges avec le client, dates
servant à choisir la version des textes ; client : pays, province, code postal (contrôlé selon le pays DE L'ADRESSE : cinq chiffres pour une
adresse française seulement), téléphone, identifiants avec leur organisme.

Écritures : version attendue (409), clé d'idempotence, point de contrôle de la pause, journal d'audit (les rubriques modifiées, jamais les
numéros). Le profil du dossier ne modifie jamais le droit principal du socle : une incohérence est SIGNALÉE (``alertes_dossier``).
Les districts judiciaires et matières proposés ne sont que des suggestions (texte libre accepté).
"""
from datetime import date, datetime, timezone as _tz
from html import escape as e
import json
import re
import secrets
from urllib.parse import quote

from .common import Stop
from . import identites56120 as I

SETTING = 'profil56120:cabinet'
SCHEMA = '''CREATE TABLE IF NOT EXISTS profil56120_dossiers(matter TEXT PRIMARY KEY, data_json TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL DEFAULT 1,
  modifie_par TEXT NOT NULL DEFAULT '', modifie_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');'''
EXPORT = (('dossiers', 'profil_territorial_des_dossiers', 'profil56120_dossiers', 'desk.sqlite3', 'matter'),)

PROVINCE_HORS = 'HORS'
DROITS_DOSSIER = {
    'CA-QC': 'Droit québécois (droit civil)', 'CA-FED': 'Droit fédéral canadien', 'CA-ON': 'Droit ontarien (common law)',
    'CA-AUTRE': 'Droit d’une autre province ou d’un territoire (common law)', 'FR': 'Droit français', 'UE': 'Droit de l’Union européenne',
    'AUTRE': 'Autre droit (à préciser)',
}
COMMON_LAW = ('CA-ON', 'CA-AUTRE')
TERRITOIRES = dict([(k, v[0]) for k, v in I.PROVINCES.items()] + [('FR', 'France'), ('AUTRE', 'Autre pays')])
DISTRICTS_QC = ('Abitibi', 'Alma', 'Arthabaska', 'Baie-Comeau', 'Beauce', 'Beauharnois', 'Bedford', 'Bonaventure', 'Charlevoix', 'Chicoutimi',
                'Drummond', 'Frontenac', 'Gaspé', 'Gatineau', 'Iberville', 'Joliette', 'Kamouraska', 'Labelle', 'Laval', 'Longueuil', 'Mégantic',
                'Mingan', 'Montmagny', 'Montréal', 'Pontiac', 'Québec', 'Richelieu', 'Rimouski', 'Roberval', 'Rouyn-Noranda', 'Saint-François',
                'Saint-Hyacinthe', 'Saint-Maurice', 'Témiscamingue', 'Terrebonne', 'Trois-Rivières')
MATIERES = ('Civil', 'Commercial', 'Familial', 'Travail', 'Administratif', 'Corporatif', 'Immobilier', 'Successions', 'Immigration', 'Pénal')
TYPES_PROCEDURE = ('Conseil (sans instance)', 'Demande introductive d’instance', 'Défense', 'Appel', 'Médiation ou négociation', 'Exécution')
LANGUES_ACTES = {'fr': 'Français', 'en': 'Anglais', 'autre': 'Autre langue'}
PAYS_CLIENT = {'CA': 'Canada', 'FR': 'France', 'AUTRE': 'Autre pays'}
DATES = (('date_faits', 'Date des faits'), ('date_acte', 'Date de l’acte ou du contrat'), ('date_introduction', 'Date d’introduction de l’instance'))
ORDRES_SUGGERES = ('Barreau du Québec', 'Chambre des notaires du Québec', 'Barreau de l’Ontario', 'Barreau de Paris')
MAX_LIGNES = 30

MESSAGES = {
    'profil_role_insuffisant': 'Seul un administrateur peut modifier le profil du cabinet.',
    'profil_dossier_role_insuffisant': 'Votre rôle ne permet pas de modifier le profil du dossier.',
    'champs_invalides': 'Certains champs sont à corriger : voyez les messages sous les champs. Rien n’a été enregistré.',
    'version_perimee': 'Le profil a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    # 5.6.129 (lot A2, A2-4) : écriture d'une rubrique retenue dans la configuration intelligente
    'profil_rubrique_inconnue': 'Rubrique du profil inconnue : rechargez la page.',
    'profil_avocat_nom_requis': 'Retenez d’abord le prénom et le nom de l’avocat : l’ordre et le numéro de membre se rangent sur sa ligne.',
}

_PRETS = set()


class Refus(Stop):
    """Refus avec un message par champ (``champs``), rendu à côté du champ par le formulaire."""

    def __init__(self, code, champs=None):
        super().__init__(code)
        self.champs = champs or {}


# ------------------------------------------------------------------------------------------------ schéma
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


def _maintenant():
    return datetime.now(_tz.utc).isoformat(timespec='seconds')


def _cle_ok(cle):
    return bool(re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', str(cle or '')))


def _texte(v, maxi=160):
    t = re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()
    if len(t) > maxi:
        raise I.Invalide('Texte trop long (%d caractères au plus).' % maxi)
    if any(ord(c) < 32 for c in t):
        raise I.Invalide('Caractère refusé.')
    return t


def _coches(v, permis):
    """Cases cochées : dict ``{code: bool}`` (formulaire) ou liste de codes (API) ; codes inconnus écartés en erreur."""
    if isinstance(v, dict):
        codes = [k for k, x in v.items() if x is True or str(x).lower() in ('1', 'true', 'on', 'oui')]
    elif isinstance(v, (list, tuple)):
        codes = [str(x) for x in v]
    elif v in (None, ''):
        codes = []
    else:
        raise I.Invalide('Choix illisible.')
    inconnus = [c for c in codes if c not in permis]
    if inconnus:
        raise I.Invalide('Choix inconnu.')
    return [c for c in permis if c in codes]


def _jour(v):
    t = str(v or '').strip()
    if not t:
        return ''
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError:
        raise I.Invalide('Date attendue au format AAAA-MM-JJ.') from None


def _lignes(data, prefixe, champs):
    """Lignes numérotées d'un formulaire (``avocat_0_nom``…) ou liste de dicts (API) ; lignes entièrement vides écartées."""
    brutes = data.get(prefixe + 's')
    if isinstance(brutes, list):
        lignes = [x for x in brutes[:MAX_LIGNES] if isinstance(x, dict)]
        return [(n, {c: x.get(c, '') for c in champs}) for n, x in enumerate(lignes)]
    out = []
    for n in range(MAX_LIGNES):
        ligne = {c: data.get('%s_%d_%s' % (prefixe, n, c), '') for c in champs}
        if any(str(v or '').strip() for v in ligne.values()):
            out.append((n, ligne))
    return out


def _identifiants(data, err):
    out = []
    for n, l in _lignes(data, 'ident', ('type', 'valeur', 'organisme')):
        if not str(l['valeur'] or '').strip():
            continue
        try:
            out.append({k: v for k, v in I.identifiant(str(l['type'] or ''), l['valeur'], l['organisme']).items() if k != 'libelle'})
        except I.Invalide as ex:
            err['ident_%d_valeur' % n] = str(ex)
    return out


# ------------------------------------------------------------------------------------------------ profil du cabinet : lecture
VIDE_CABINET = {'province': '', 'langues': [], 'devise': '', 'locale': '', 'regles': '', 'inscriptions': {'tps': '', 'tvq': '', 'tvh': ''},
                'banque': {}, 'banque_titulaire': '', 'identifiants': [], 'bureaux': [], 'avocats': [], 'version': 0, 'cle': '',
                'modifie_par': '', 'modifie_le': ''}


def profil_cabinet(desk):
    """Profil enregistré du cabinet (copie) ; valeurs vides si rien n'est réglé. Ne lève jamais."""
    out = json.loads(json.dumps(VIDE_CABINET))
    try:
        brut = desk.settings(SETTING, None)
    except Exception:   # noqa: BLE001 — bureau sans réglages
        brut = None
    if isinstance(brut, dict):
        for k in out:
            if k in brut and isinstance(brut[k], type(out[k])):
                out[k] = brut[k]
    return out


def _droit_cabinet(desk):
    from .juridiction56120 import droit_cabinet
    return droit_cabinet(desk)


def devise(desk):
    """Devise du cabinet : réglage du profil, sinon celle du profil de juridiction (CAD pour le Québec)."""
    from .juridiction56120 import profil_du_droit
    return profil_cabinet(desk)['devise'] or profil_du_droit(_droit_cabinet(desk))['devise']


def locale(desk):
    """Format des montants et des dates : réglage du profil, sinon celui du profil de juridiction (``fr-CA`` pour le Québec)."""
    from .juridiction56120 import profil_du_droit
    return profil_cabinet(desk)['locale'] or profil_du_droit(_droit_cabinet(desk))['locale']


def montant(desk, centimes_):
    """Montant mis en forme selon la devise et le format du cabinet (``1 234,56 $`` pour un cabinet québécois)."""
    return I.montant(centimes_, devise(desk), locale(desk))


def fuseau_bureau(desk, bureau=None):
    """Fuseau d'un bureau (nom ou rang) ; bureau inconnu ou sans fuseau : celui du cabinet (``juridiction56120.fuseau``)."""
    from .juridiction56120 import fuseau, _valide
    bureaux = profil_cabinet(desk)['bureaux']
    trouve = None
    if isinstance(bureau, int) and 0 <= bureau < len(bureaux):
        trouve = bureaux[bureau]
    elif bureau:
        trouve = next((b for b in bureaux if str(b.get('nom') or '').lower() == str(bureau).lower()), None)
    nom = _valide(str((trouve or {}).get('fuseau') or ''))
    return nom or fuseau(desk)


def manquants_cabinet(desk):
    """Rubriques du profil du cabinet à compléter (cabinet d'un droit autre que le droit français seulement : un cabinet français n'est
    pas sollicité). Jamais déduites : demandées."""
    if _droit_cabinet(desk) == 'FR':
        return []
    p = profil_cabinet(desk)
    out = []
    if not p['province']:
        out.append('Province ou territoire d’exercice')
    if not p['langues']:
        out.append('Langues de travail')
    if not p['avocats'] or any(not a.get('numero') for a in p['avocats']):
        out.append('Ordre professionnel et numéro de membre de chaque avocat')
    if not p['bureaux']:
        out.append('Bureaux et fuseau horaire')
    return out


def resume_cabinet(desk):
    """Résumé lisible (pour l'assistant et l'API) : aucun numéro de compte complet."""
    p = profil_cabinet(desk)
    return {'droit': _droit_cabinet(desk), 'province': p['province'], 'province_libelle': _libelle_province(p['province']),
            'langues': p['langues'], 'devise': devise(desk), 'locale': locale(desk),
            'inscriptions': {k: bool(v) for k, v in p['inscriptions'].items()}, 'banque': I.masquer_compte(p['banque']),
            'identifiants': [{'type': x['type'], 'organisme': x['organisme']} for x in p['identifiants']],
            'bureaux': [{'nom': b.get('nom', ''), 'fuseau': b.get('fuseau') or ''} for b in p['bureaux']],
            'avocats': len(p['avocats']), 'manquants': manquants_cabinet(desk), 'version': p['version']}


def _libelle_province(code):
    if code == PROVINCE_HORS:
        return 'Hors du Canada'
    return I.libelle_province(code)


# ------------------------------------------------------------------------------------------------ profil du cabinet : écriture
def _lire_cabinet(desk, data, actuel):
    err, p = {}, {}

    def champ(nom, fn):
        try:
            return fn()
        except I.Invalide as ex:
            err[nom] = str(ex)
            return actuel.get(nom, '') if not isinstance(actuel.get(nom), (list, dict)) else actuel.get(nom)

    def _prov():
        v = str(data.get('province') or '').strip().upper()
        return PROVINCE_HORS if v == PROVINCE_HORS else I.province(v)
    p['province'] = champ('province', _prov)
    p['langues'] = champ('langues', lambda: _coches(data.get('langues'), tuple(I.LANGUES)))

    def _devise():
        v = str(data.get('devise') or '').strip().upper()
        if v and v not in I.DEVISES:
            raise I.Invalide('Devise non prise en charge.')
        return v
    p['devise'] = champ('devise', _devise)

    def _locale():
        v = str(data.get('locale') or '').strip()
        if v and v not in I.LOCALES:
            raise I.Invalide('Format non pris en charge.')
        return v
    p['locale'] = champ('locale', _locale)
    p['regles'] = champ('regles', lambda: _texte(data.get('regles'), 500))
    p['inscriptions'] = {}
    for k in I.INSCRIPTIONS:
        try:
            p['inscriptions'][k] = I.inscription(k, data.get(k))
        except I.Invalide as ex:
            err[k] = str(ex)
    try:
        p['banque'] = I.banque_ca(data.get('banque_transit'), data.get('banque_institution'), data.get('banque_compte'))
    except I.Invalide as ex:
        nom, _, texte = str(ex).partition(':')
        err['banque_' + nom] = texte
        p['banque'] = actuel['banque']
    p['banque_titulaire'] = champ('banque_titulaire', lambda: _texte(data.get('banque_titulaire'), 120))
    p['identifiants'] = _identifiants(data, err)
    avocats = []
    for n, l in _lignes(data, 'avocat', ('nom', 'compte', 'ordre', 'numero')):
        try:
            a = {'nom': _texte(l['nom'], 120), 'compte': _texte(l['compte'], 120), 'ordre': _texte(l['ordre'], 120), 'numero': _texte(l['numero'], 40)}
        except I.Invalide as ex:
            err['avocat_%d_nom' % n] = str(ex)
            continue
        if not a['nom'] and (a['numero'] or a['ordre']):
            err['avocat_%d_nom' % n] = 'Indiquez le nom de l’avocat.'
            continue
        if a['nom'] and (a['ordre'] or a['numero'] or a['compte']):
            avocats.append(a)
    p['avocats'] = avocats
    bureaux = []
    from .juridiction56120 import _valide
    for n, l in _lignes(data, 'bureau', ('nom', 'ville', 'province', 'code_postal', 'fuseau')):
        try:
            b = {'nom': _texte(l['nom'], 120), 'ville': _texte(l['ville'], 120)}
            prov = str(l['province'] or '').strip().upper()
            b['province'] = PROVINCE_HORS if prov == PROVINCE_HORS else I.province(prov)
        except I.Invalide as ex:
            err['bureau_%d_province' % n] = str(ex)
            continue
        try:
            b['code_postal'] = I.code_postal(l['code_postal'], 'CA' if b['province'] and b['province'] != PROVINCE_HORS else '')
        except I.Invalide as ex:
            err['bureau_%d_code_postal' % n] = str(ex)
            continue
        fz = str(l['fuseau'] or '').strip()
        if fz and not _valide(fz):
            err['bureau_%d_fuseau' % n] = 'Fuseau horaire inconnu.'
            continue
        b['fuseau'] = fz
        if not b['nom']:
            err['bureau_%d_nom' % n] = 'Indiquez le nom du bureau.'
            continue
        bureaux.append(b)
    p['bureaux'] = bureaux
    return p, err


def enregistrer_profil_cabinet(desk, owner, role, data):
    """Administrateur ; ``data`` : champs du formulaire, ``version`` (attendue), ``cle`` (idempotence). Ne touche ni au droit du cabinet,
    ni au fuseau de l'agenda, ni aux dossiers."""
    if role != 'administrateur':
        raise Stop('profil_role_insuffisant')
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('cle_requise')
    actuel = profil_cabinet(desk)
    if actuel['cle'] == cle:
        return {'version': actuel['version'], 'message': 'Profil du cabinet enregistré.'}
    try:
        attendue = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != actuel['version']:
        raise Stop('version_perimee')
    nouveau, err = _lire_cabinet(desk, data, actuel)
    if err:
        raise Refus('champs_invalides', err)
    from .pause5629 import checkpoint
    checkpoint(desk)
    modifies = sorted(k for k in nouveau if nouveau[k] != actuel.get(k))
    etat = {**nouveau, 'version': actuel['version'] + 1, 'cle': cle, 'modifie_par': str(owner or '')[:120], 'modifie_le': _maintenant()}
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING, json.dumps(etat, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('profil56120_cabinet', {'version': etat['version'], 'rubriques': modifies, 'owner': owner})
    return {'version': etat['version'], 'rubriques': modifies, 'message': 'Profil du cabinet enregistré.'}


# ------------------------------------------------------------------------------------------------ 5.6.129 (lot A2, A2-4) : une valeur à la fois
# La configuration intelligente (``configuration56128`` et ``configuration56129``) écrit ici, UNE rubrique à la fois, les identifiants
# canadiens que l'avocat a retenus. Aucun second chemin : le profil enregistré est relu, la rubrique remplacée, puis tout repasse par
# ``enregistrer_profil_cabinet`` (administrateur, version attendue, clé d'idempotence, contrôles de format, point de pause, journal).
RUBRIQUES_VALEUR = ('province', 'ordre', 'numero_membre', 'tps', 'tvq', 'tvh') + tuple('ident:' + k for k in ('neq', 'ne_federal', 'corporations_canada'))


def _donnees_formulaire(p):
    """Profil enregistré remis sous la forme que lit ``_lire_cabinet`` : le réécrire tel quel ne change rien."""
    b = p['banque'] or {}
    data = {'province': p['province'], 'langues': list(p['langues']), 'devise': p['devise'], 'locale': p['locale'], 'regles': p['regles'],
            'banque_transit': b.get('transit', ''), 'banque_institution': b.get('institution', ''), 'banque_compte': b.get('compte', ''),
            'banque_titulaire': p['banque_titulaire'], 'idents': [dict(x) for x in p['identifiants']],
            'avocats': [dict(a) for a in p['avocats']], 'bureaus': [dict(x) for x in p['bureaux']]}
    for k in I.INSCRIPTIONS:
        data[k] = p['inscriptions'].get(k, '')
    return data


def _ligne_avocat(avocats, nom_avocat):
    from .common import fold
    cible = fold(re.sub(r'\s+', ' ', str(nom_avocat or '')).strip())
    return next((a for a in avocats if cible and fold(re.sub(r'\s+', ' ', str(a.get('nom') or '')).strip()) == cible), None)


def valeur_cabinet(desk, rubrique, nom_avocat=''):
    """Valeur enregistrée d'une rubrique (``RUBRIQUES_VALEUR``) ; ``ordre`` et ``numero_membre`` : ceux de l'avocat nommé. '' si absente."""
    p = profil_cabinet(desk)
    if rubrique == 'province':
        return p['province']
    if rubrique in I.INSCRIPTIONS:
        return p['inscriptions'].get(rubrique, '')
    if rubrique in ('ordre', 'numero_membre'):
        a = _ligne_avocat(p['avocats'], nom_avocat)
        return str((a or {}).get('numero' if rubrique == 'numero_membre' else 'ordre') or '')
    if rubrique.startswith('ident:'):
        return next((str(x.get('valeur') or '') for x in p['identifiants'] if x.get('type') == rubrique[6:]), '')
    return ''


def ecrire_valeur_cabinet(desk, owner, role, rubrique, valeur, nom_avocat=''):
    """Remplace UNE rubrique du profil du cabinet par la valeur retenue par l'avocat (administrateur). ``ordre`` et ``numero_membre`` vont
    sur la ligne de l'avocat nommé (créée au besoin) ; un identifiant remplace celui du même type ; le reste du profil est réécrit à
    l'identique. Le numéro de membre est saisi tel quel : aucun contrôle de format (il n'est jamais refusé pour sa forme)."""
    if role != 'administrateur':
        raise Stop('profil_role_insuffisant')
    if rubrique not in RUBRIQUES_VALEUR:
        raise Stop('profil_rubrique_inconnue')
    p = profil_cabinet(desk)
    data = _donnees_formulaire(p)
    valeur = re.sub(r'\s+', ' ', str(valeur or '')).strip()
    if rubrique == 'province':
        data['province'] = valeur
    elif rubrique in I.INSCRIPTIONS:
        data[rubrique] = valeur
    elif rubrique in ('ordre', 'numero_membre'):
        if not str(nom_avocat or '').strip():
            raise Stop('profil_avocat_nom_requis')
        a = _ligne_avocat(data['avocats'], nom_avocat)
        if a is None:
            a = {'nom': re.sub(r'\s+', ' ', str(nom_avocat)).strip(), 'compte': '', 'ordre': '', 'numero': ''}
            data['avocats'].append(a)
        a['numero' if rubrique == 'numero_membre' else 'ordre'] = valeur
    else:
        type_ = rubrique[6:]
        data['idents'] = [x for x in data['idents'] if x.get('type') != type_] + [{'type': type_, 'valeur': valeur, 'organisme': ''}]
    data.update(cle='cfg129-' + secrets.token_hex(10), version=p['version'])
    return enregistrer_profil_cabinet(desk, owner, role, data)


# ------------------------------------------------------------------------------------------------ profil du dossier
VIDE_DOSSIER = {'droits': [], 'droits_precision': '', 'territoire': '', 'juridiction': '', 'district': '', 'sans_juridiction': False,
                'matiere': '', 'type_procedure': '', 'langue_actes': '', 'langue_client': '', 'date_faits': '', 'date_acte': '',
                'date_introduction': '', 'client_pays': '', 'client_province': '', 'client_code_postal': '', 'client_telephone': '',
                'client_identifiants': []}


def _ligne_dossier(desk, mid):
    try:
        return desk.db.execute('SELECT data_json, version, cle FROM profil56120_dossiers WHERE matter=?', (str(mid),)).fetchone()
    except Exception:   # noqa: BLE001 — table pas encore créée : profil vide
        return None


def profil_dossier(desk, mid):
    """Profil territorial enregistré du dossier (copie, valeurs vides si rien n'est réglé) ; ``version`` comprise. Ne lève jamais."""
    out = json.loads(json.dumps(VIDE_DOSSIER))
    row = _ligne_dossier(desk, mid)
    if row:
        try:
            brut = json.loads(row[0] or '{}')
        except ValueError:
            brut = {}
        for k in out:
            if k in brut and isinstance(brut[k], type(out[k])):
                out[k] = brut[k]
    out['version'] = int(row[1]) if row else 0
    return out


def _lire_dossier(data):
    err, p = {}, {}

    def champ(nom, fn, defaut=''):
        try:
            return fn()
        except I.Invalide as ex:
            err[nom] = str(ex)
            return defaut
    p['droits'] = champ('droits', lambda: _coches(data.get('droits'), tuple(DROITS_DOSSIER)), [])
    p['droits_precision'] = champ('droits_precision', lambda: _texte(data.get('droits_precision'), 160))
    if 'AUTRE' in p['droits'] and not p['droits_precision']:
        err['droits_precision'] = 'Précisez l’autre droit applicable.'

    def _choix(nom, permis):
        v = str(data.get(nom) or '').strip()
        if v and v not in permis:
            raise I.Invalide('Choix inconnu.')
        return v
    p['territoire'] = champ('territoire', lambda: _choix('territoire', TERRITOIRES))
    for k in ('juridiction', 'district', 'matiere', 'type_procedure'):
        p[k] = champ(k, lambda k=k: _texte(data.get(k), 160))
    sj = data.get('sans_juridiction')
    p['sans_juridiction'] = sj is True or str(sj).lower() in ('1', 'true', 'on', 'oui')
    p['langue_actes'] = champ('langue_actes', lambda: _choix('langue_actes', LANGUES_ACTES))
    p['langue_client'] = champ('langue_client', lambda: _choix('langue_client', LANGUES_ACTES))
    for k, _lib in DATES:
        p[k] = champ(k, lambda k=k: _jour(data.get(k)))
    p['client_pays'] = champ('client_pays', lambda: _choix('client_pays', PAYS_CLIENT))
    p['client_province'] = champ('client_province', lambda: I.province(data.get('client_province')))
    if p['client_province'] and p['client_pays'] != 'CA':
        err['client_province'] = 'Une province se choisit pour une adresse au Canada : indiquez le pays.'
    # Code postal contrôlé selon le pays DE L'ADRESSE du client (cinq chiffres pour une adresse française seulement).
    p['client_code_postal'] = champ('client_code_postal', lambda: I.code_postal(data.get('client_code_postal'), p['client_pays']))

    def _tel():
        t = I.telephone(data.get('client_telephone'))
        return t['affiche'] if t else ''
    p['client_telephone'] = champ('client_telephone', _tel)
    p['client_identifiants'] = _identifiants(data, err)
    return p, err


def enregistrer_profil_dossier(desk, owner, role, mid, data):
    """Avocat ou administrateur (accès au dossier vérifié par l'appelant) ; ``version``, ``cle``. Le droit principal du dossier
    (``juridiction56120``) n'est jamais modifié ici, et aucun champ n'est rempli d'après un autre."""
    if role not in ('administrateur', 'avocat'):
        raise Stop('profil_dossier_role_insuffisant')
    ensure_schema(desk)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('cle_requise')
    row = _ligne_dossier(desk, mid)
    if row and row[2] == cle:
        return {'version': int(row[1]), 'message': 'Profil du dossier enregistré.', 'a_demander': manquants_dossier(desk, mid)}
    version = int(row[1]) if row else 0
    try:
        attendue = int(data.get('version', version))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != version:
        raise Stop('version_perimee')
    nouveau, err = _lire_dossier(data)
    if err:
        raise Refus('champs_invalides', err)
    from .pause5629 import checkpoint
    checkpoint(desk)
    avant = profil_dossier(desk, mid)
    modifies = sorted(k for k in nouveau if nouveau[k] != avant.get(k))
    desk.db.execute('INSERT OR REPLACE INTO profil56120_dossiers(matter, data_json, version, modifie_par, modifie_le, cle) VALUES(?,?,?,?,?,?)',
                    (str(mid), json.dumps(nouveau, ensure_ascii=False), version + 1, str(owner or '')[:120], _maintenant(), cle))
    desk.db.commit()
    desk.audit('profil56120_dossier', {'matter': str(mid), 'version': version + 1, 'rubriques': modifies, 'owner': owner})
    return {'version': version + 1, 'rubriques': modifies, 'message': 'Profil du dossier enregistré.', 'a_demander': manquants_dossier(desk, mid)}


QUESTIONS = {
    'droits': 'Quels droits s’appliquent à ce dossier (provincial, fédéral, autre) ? Ils ne sont jamais déduits de la langue, de l’adresse ni '
              'du droit du cabinet.',
    'territoire': 'Dans quelle province ou quel pays siège la juridiction ?',
    'juridiction': 'Devant quelle juridiction le dossier est-il ou sera-t-il porté ? Cochez « Sans juridiction » pour un dossier de conseil.',
    'district': 'Dans quel district judiciaire ?',
    'matiere': 'Quelle est la matière du dossier ?',
    'type_procedure': 'Quel est le type de procédure (ou « Conseil (sans instance) ») ?',
    'langue_actes': 'En quelle langue les actes sont-ils rédigés ?',
    'langue_client': 'En quelle langue échange-t-on avec le client ?',
    'dates': 'Quelles dates servent à choisir la version des textes (date des faits, de l’acte ou du contrat, de l’introduction de l’instance) ?',
}
LIBELLES = {'droits': 'Droits applicables', 'territoire': 'Province ou pays de la juridiction', 'juridiction': 'Juridiction',
            'district': 'District judiciaire', 'matiere': 'Matière', 'type_procedure': 'Type de procédure', 'langue_actes': 'Langue des actes',
            'langue_client': 'Langue des échanges avec le client', 'dates': 'Dates pertinentes (version des textes)'}


def manquants_dossier(desk, mid):
    """[{'champ', 'libelle', 'question'}] : ce que l'écran et l'assistant demandent. Rien n'est jamais rempli d'office."""
    p = profil_dossier(desk, mid)
    champs = []
    if not p['droits']:
        champs.append('droits')
    if not p['sans_juridiction']:
        if not p['territoire']:
            champs.append('territoire')
        if not p['juridiction']:
            champs.append('juridiction')
        if p['territoire'] == 'QC' and not p['district']:
            champs.append('district')
    for k in ('matiere', 'type_procedure', 'langue_actes', 'langue_client'):
        if not p[k]:
            champs.append(k)
    if not any(p[k] for k, _ in DATES):
        champs.append('dates')
    return [{'champ': c, 'libelle': LIBELLES[c], 'question': QUESTIONS[c]} for c in champs]


def alertes_dossier(desk, mid):
    """Incohérences signalées (jamais corrigées d'office) entre le droit principal du socle et les droits applicables cochés."""
    from .juridiction56120 import etat_dossier, libelle
    p = profil_dossier(desk, mid)
    etat = etat_dossier(desk, mid)
    out = []
    if p['droits'] and etat['effectif'] not in p['droits']:
        out.append('Le droit principal retenu pour les délais, les sources et les modèles (%s%s) ne figure pas parmi les droits applicables cochés : '
                   'réglez le droit principal ou corrigez la liste.' % (libelle(etat['effectif']).lower(), '' if etat['droit'] else ', celui du cabinet'))
    if any(d in COMMON_LAW for d in p['droits']):
        out.append('Common law d’une autre province : aucun profil n’est encore pris en charge ; aucune règle québécoise ni française ne '
                   's’applique d’office. Traitement manuel par l’avocat.')
    if not p['droits'] and p['territoire'] and p['territoire'] not in ('QC', 'FR') and not etat['droit']:
        out.append('La juridiction siège hors du Québec et de la France : le droit du cabinet n’est pas présumé. Indiquez les droits applicables.')
    return out


def _liste_droits(p):
    noms = [DROITS_DOSSIER[d] for d in p['droits'] if d in DROITS_DOSSIER]
    if 'AUTRE' in p['droits'] and p['droits_precision']:
        noms = [n if n != DROITS_DOSSIER['AUTRE'] else 'Autre droit : %s' % p['droits_precision'] for n in noms]
    return noms


def consigne_assistant(desk, mid):
    """Texte remis à l'assistant (profil territorial du dossier) : valeurs saisies par l'avocat, questions à poser pour ce qui manque, règles
    de prudence. Aucun numéro d'identification ni coordonnée n'y figure."""
    from .juridiction56120 import etat_dossier, libelle
    p = profil_dossier(desk, mid)
    etat = etat_dossier(desk, mid)
    pc = profil_cabinet(desk)
    l = ['Profil territorial du dossier %s (saisi par l’avocat ; ne rien déduire de la langue ni de l’adresse) :' % mid]
    droits = _liste_droits(p)
    l.append('- Droits applicables : %s.' % ('; '.join(droits) if droits else
                                              'NON RENSEIGNÉS — à demander à l’avocat avant toute analyse ; ne pas les déduire de la langue, de l’adresse '
                                              'ni du droit du cabinet'))
    l.append('- Droit principal (délais, sources, modèles) : %s%s.' % (libelle(etat['effectif']), '' if etat['droit'] else ' (celui du cabinet, non confirmé pour ce dossier)'))
    if p['sans_juridiction']:
        l.append('- Juridiction : sans objet (dossier de conseil).')
    else:
        l.append('- Juridiction : %s ; province ou pays : %s ; district : %s.' % (p['juridiction'] or 'à demander', TERRITOIRES.get(p['territoire'], 'à demander'),
                                                                                  p['district'] or ('à demander' if p['territoire'] == 'QC' else 'sans objet ou à demander')))
    l.append('- Matière : %s ; type de procédure : %s (terme repris tel quel).' % (p['matiere'] or 'à demander', p['type_procedure'] or 'à demander'))
    l.append('- Langue des actes : %s ; langue des échanges avec le client : %s.' % (LANGUES_ACTES.get(p['langue_actes'], 'à demander'),
                                                                                    LANGUES_ACTES.get(p['langue_client'], 'à demander')))
    dates = ['%s %s' % (lib.lower(), p[k]) for k, lib in DATES if p[k]]
    l.append('- Dates servant à choisir la version des textes : %s.' % ('; '.join(dates) if dates else 'à demander'))
    l.append('- Cabinet : %s ; province d’exercice : %s.' % (libelle(etat['cabinet']), _libelle_province(pc['province']) or 'non renseignée'))
    for a in alertes_dossier(desk, mid):
        l.append('- Attention : ' + a)
    questions = manquants_dossier(desk, mid)
    if questions:
        l.append('Questions à poser à l’avocat avant de conclure :')
        l.extend('- ' + q['question'] for q in questions)
    l.append('Règles : distinguer règles fédérales, provinciales et procédurales ; aucune transposition depuis le droit français ou américain ; '
             'si le droit applicable est indéterminé, poser la question au lieu de choisir.')
    return '\n'.join(l)


def contexte_assistant(desk, mid):
    """Bloc ajouté au contexte d'un appel de modèle pour ce dossier (``learning392.learning_context``) ; ``None`` pour un cabinet et un
    dossier de droit français sans profil saisi (rien ne change pour eux)."""
    from .juridiction56120 import droit, droit_cabinet
    if not mid:
        return None
    p = profil_dossier(desk, mid)
    if droit_cabinet(desk) == 'FR' and droit(desk, mid) == 'FR' and not p['version']:
        return None
    out = {'droits': p['droits'], 'a_demander': [q['champ'] for q in manquants_dossier(desk, mid)], 'consigne': consigne_assistant(desk, mid)}
    try:   # 5.6.120 (lot QB, § 15.9) : règles applicables du territoire, sources applicables séparées des sources comparatives
        from .delais_qc56120 import contexte_ia
        regles = contexte_ia(desk, mid)
    except Exception:   # noqa: BLE001 — registre illisible : le contexte reste celui du profil
        regles = None
    if regles:
        out['regles_territoriales'] = regles
        lignes = ['Règles de délai applicables (registre du territoire, à vérifier par l’avocat) : %s.' % (
            '; '.join('%s [%s]' % (r['libelle'], ', '.join(r['sources'])) for r in regles['regles_applicables']) or 'aucune'),
                  'Sources APPLICABLES : %s.' % ('; '.join(regles['sources_applicables']) or 'aucune'),
                  'Sources COMPARATIVES (jamais appliquées) : %s.' % '; '.join(regles['sources_comparatives'])]
        if regles.get('question'):
            lignes.append('Question à poser avant toute analyse : ' + regles['question'])
        out['consigne'] += chr(10) + chr(10).join(lignes)
    return out


# ------------------------------------------------------------------------------------------------ écrans
def _opt(valeurs, actuel, vide=None):
    out = '<option value="">%s</option>' % e(vide) if vide is not None else ''
    return out + ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == actuel else '', e(v)) for k, v in valeurs.items())


def _champ(lib, nom, valeur='', aide='', type_='text', liste='', maxi=160, attrs=''):
    return ('<label class="d98-champ">%s<input type="%s" name="%s" value="%s" maxlength="%d"%s%s>%s'
            '<span class="d97-erreur" data-erreur="%s" role="alert"></span></label>') % (
        e(lib), type_, e(nom, quote=True), e(str(valeur or ''), quote=True), maxi, (' list="%s"' % e(liste, quote=True)) if liste else '', attrs,
        ('<small class="ax-muted">%s</small>' % e(aide)) if aide else '', e(nom, quote=True))


def _select(lib, nom, options, aide=''):
    # ``data-c5670`` : la liste n'est pas une liste de dossiers (``v5670.js`` ajoute sinon une recherche de dossier aux listes « client… »)
    return ('<label class="d98-champ">%s<select name="%s" data-c5670="sans">%s</select>%s<span class="d97-erreur" data-erreur="%s" role="alert"></span></label>') % (
        e(lib), e(nom, quote=True), options, ('<small class="ax-muted">%s</small>' % e(aide)) if aide else '', e(nom, quote=True))


def _datalist(ident, valeurs):
    return '<datalist id="%s">%s</datalist>' % (e(ident, quote=True), ''.join('<option value="%s">' % e(v, quote=True) for v in valeurs))


def _lignes_identifiants(idents, n_vides=1):
    types = dict((k, v['libelle']) for k, v in I.IDENTIFIANTS.items())
    rangs = list(idents) + [{}] * n_vides
    out = ''
    for n, x in enumerate(rangs[:MAX_LIGNES]):
        out += ('<div class="d98-grille p120-ligne" data-p120-ident="%d">%s%s%s</div>') % (
            n, _select('Type d’identifiant', 'ident_%d_type' % n, _opt(types, x.get('type', 'neq' if not x else ''))),
            _champ('Numéro', 'ident_%d_valeur' % n, x.get('valeur', ''), maxi=40),
            _champ('Organisme d’origine', 'ident_%d_organisme' % n, x.get('organisme', ''), 'Rempli d’après le type si laissé vide.'))
    return out


def _membres_avocats(desk):
    try:
        from .membres5650 import directory
        return [(m['owner'], m['name']) for m in directory(desk).values() if m.get('role') in ('avocat', 'administrateur') and m['owner'] != 'cabinet']
    except Exception:   # noqa: BLE001 — annuaire indisponible : seules les lignes enregistrées et une ligne libre
        return []


def section_html(desk, prefix, role):
    """Paramètres › Cabinet › Profil du cabinet (sous « Droit applicable ») ; lecture seule hors administrateur."""
    from .juridiction56120 import PREFIXE, libelle
    p = profil_cabinet(desk)
    manq = manquants_cabinet(desk)
    langues = ', '.join(I.LANGUES[x] for x in p['langues']) or 'non renseignées'
    resume = ('<dl class="j120-resume" data-p120-province="%s"><div><dt>Code du profil</dt><dd>%s (%s)</dd></div>'
              '<div><dt>Province ou territoire d’exercice</dt><dd>%s</dd></div><div><dt>Langues de travail</dt><dd>%s</dd></div>'
              '<div><dt>Devise et format</dt><dd>%s · %s</dd></div><div><dt>Avocats inscrits</dt><dd>%d</dd></div></dl>') % (
        e(p['province'], quote=True), e(_droit_cabinet(desk)), e(libelle(_droit_cabinet(desk))), e(_libelle_province(p['province']) or 'non renseignée'),
        e(langues), e(devise(desk)), e(I.montant(123456, devise(desk), locale(desk))), len(p['avocats']))
    alerte = ''
    if manq:
        alerte = ('<div class="ax-alert" role="status" data-p120-manquants-cabinet="%d"><p>À compléter (rien n’est déduit du droit du cabinet, de '
                  'la langue ni de l’adresse) :</p><ul>%s</ul></div>') % (len(manq), ''.join('<li>%s</li>' % e(x) for x in manq))
    note = ('<p class="ax-muted">La province d’exercice est un champ distinct du code du profil : un cabinet québécois peut traiter un dossier '
            'fédéral ou d’une autre province. Aucun numéro de membre n’est contrôlé selon un format français.</p>')
    if role != 'administrateur':
        return ('<section class="ax-card p120" id="profil56120"><h2>Profil du cabinet</h2>%s%s%s<p class="ax-muted">Seul un administrateur peut '
                'modifier le profil du cabinet.</p></section>') % (resume, alerte, note)
    provinces = dict([(k, v[0]) for k, v in I.PROVINCES.items()] + [(PROVINCE_HORS, 'Hors du Canada')])
    langues_html = ''.join('<label class="ax-check"><input type="checkbox" name="langues.%s"%s> %s</label>' % (
        k, ' checked' if k in p['langues'] else '', e(v)) for k, v in I.LANGUES.items())
    avocats = list(p['avocats'])
    connus = {a.get('compte') for a in avocats if a.get('compte')}
    avocats += [{'nom': nom, 'compte': owner, 'ordre': '', 'numero': ''} for owner, nom in _membres_avocats(desk) if owner not in connus]
    avocats.append({})
    lignes_av = ''.join(('<div class="d98-grille p120-ligne" data-p120-avocat="%d"><input type="hidden" name="avocat_%d_compte" value="%s">%s%s%s</div>') % (
        n, n, e(a.get('compte', ''), quote=True), _champ('Avocat', 'avocat_%d_nom' % n, a.get('nom', ''), maxi=120),
        _champ('Ordre professionnel', 'avocat_%d_ordre' % n, a.get('ordre', ''), liste='p120-ordres', maxi=120),
        _champ('Numéro de membre', 'avocat_%d_numero' % n, a.get('numero', ''), 'Saisi tel quel : aucun contrôle de format.', maxi=40))
        for n, a in enumerate(avocats[:MAX_LIGNES]))
    bureaux = list(p['bureaux']) + [{}]
    fuseaux = dict((f, f) for f in I.FUSEAUX_BUREAUX)
    lignes_bu = ''.join(('<div class="d98-grille p120-ligne" data-p120-bureau="%d">%s%s%s%s%s</div>') % (
        n, _champ('Bureau', 'bureau_%d_nom' % n, b.get('nom', ''), maxi=120), _champ('Ville', 'bureau_%d_ville' % n, b.get('ville', ''), maxi=120),
        _select('Province', 'bureau_%d_province' % n, _opt(provinces, b.get('province', ''), '—')),
        _champ('Code postal', 'bureau_%d_code_postal' % n, b.get('code_postal', ''), maxi=12),
        _select('Fuseau horaire', 'bureau_%d_fuseau' % n, _opt(fuseaux, b.get('fuseau', ''), 'Celui du cabinet')))
        for n, b in enumerate(bureaux[:MAX_LIGNES]))
    insc = ''.join(_champ(v['libelle'], k, p['inscriptions'].get(k, ''), 'Organisme : %s ; exemple %s. Aucun calcul de taxe ici.' % (v['organisme'], v['exemple']), maxi=24)
                   for k, v in I.INSCRIPTIONS.items())
    b = p['banque'] or {}
    formulaire = ('<form class="d97-form d98-form p120-cabinet" data-d97-api="%sprofil-cabinet" data-d97-apres="recharger" novalidate>'
                  '<input type="hidden" name="cle" value="%s"><input type="hidden" name="version" value="%d">%s'
                  '<fieldset><legend>Exercice</legend><div class="d98-grille">%s%s%s</div>'
                  '<div class="p120-langues" role="group" aria-label="Langues de travail"><span>Langues de travail</span>%s'
                  '<span class="d97-erreur" data-erreur="langues" role="alert"></span></div>'
                  '<label class="d98-champ">Règles professionnelles et documentaires applicables<textarea name="regles" maxlength="500" rows="2">%s</textarea>'
                  '<span class="d97-erreur" data-erreur="regles" role="alert"></span></label></fieldset>'
                  '<fieldset><legend>Avocats : ordre professionnel et numéro de membre</legend>%s</fieldset>'
                  '<fieldset><legend>Bureaux et fuseau horaire</legend>%s</fieldset>'
                  '<fieldset><legend>Inscriptions fiscales</legend><div class="d98-grille">%s</div></fieldset>'
                  '<fieldset><legend>Identifiants du cabinet</legend>%s</fieldset>'
                  '<fieldset><legend>Coordonnées bancaires canadiennes</legend><p class="ax-muted">Aucun IBAN n’est exigé pour un compte canadien.</p>'
                  '<div class="d98-grille">%s%s%s%s</div></fieldset>'
                  '<div class="d98-actions"><button class="ax-btn" type="submit">Enregistrer le profil du cabinet</button>'
                  '<span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
        e(PREFIXE, quote=True), secrets.token_hex(12), p['version'], _datalist('p120-ordres', ORDRES_SUGGERES),
        _select('Province ou territoire d’exercice', 'province', _opt(provinces, p['province'], 'Non renseignée')),
        _select('Devise', 'devise', _opt(I.DEVISES, p['devise'], 'Celle du droit du cabinet')),
        _select('Format des montants et des dates', 'locale', _opt(I.LOCALES, p['locale'], 'Celui du droit du cabinet')),
        langues_html, e(p['regles']), lignes_av, lignes_bu, insc, _lignes_identifiants(p['identifiants']),
        _champ('Transit (succursale)', 'banque_transit', b.get('transit', ''), maxi=5, attrs=' inputmode="numeric"'),
        _champ('Institution', 'banque_institution', b.get('institution', ''), maxi=3, attrs=' inputmode="numeric"'),
        _champ('Compte', 'banque_compte', b.get('compte', ''), maxi=12, attrs=' inputmode="numeric" autocomplete="off"'),
        _champ('Titulaire du compte', 'banque_titulaire', p['banque_titulaire'], maxi=120))
    return ('<section class="ax-card p120" id="profil56120"><h2>Profil du cabinet</h2>%s%s%s<details class="p120-details"%s><summary class="ax-btn ghost">'
            'Modifier le profil du cabinet</summary>%s</details></section>') % (resume, alerte, note, ' open' if manq else '', formulaire)


def carte_dossier(desk, acteur, prefix, m):
    """Fiche du dossier, onglet Juridiction : carte « Profil territorial du dossier » (ce qui est saisi, ce qui manque, incohérences, formulaire
    pour l'avocat ou l'administrateur). Ne lève jamais."""
    try:
        from . import dossiers5697 as D
        from .juridiction56120 import PREFIXE
        a = D._acteur(acteur)
        mid = str((m or {}).get('id') or '')
        if not mid:
            return ''
        p = profil_dossier(desk, mid)
        manq = manquants_dossier(desk, mid)
        alertes = alertes_dossier(desk, mid)
        droits = _liste_droits(p)
        dates = ', '.join('%s : %s' % (lib, I.date_affichee(p[k], locale(desk))) for k, lib in DATES if p[k]) or '—'
        juri = 'sans juridiction (conseil)' if p['sans_juridiction'] else ' · '.join(x for x in (p['juridiction'], TERRITOIRES.get(p['territoire'], ''), p['district']) if x) or '—'
        resume = ('<dl class="j120-resume"><div><dt>Droits applicables</dt><dd data-p120-droits="%s">%s</dd></div><div><dt>Juridiction et district</dt><dd>%s</dd></div>'
                  '<div><dt>Matière et type de procédure</dt><dd>%s</dd></div><div><dt>Langues (actes · client)</dt><dd>%s · %s</dd></div>'
                  '<div><dt>Dates pertinentes</dt><dd>%s</dd></div></dl>') % (
            e(','.join(p['droits']), quote=True), e('; '.join(droits) or 'à préciser'), e(juri),
            e(' · '.join(x for x in (p['matiere'], p['type_procedure']) if x) or '—'), e(LANGUES_ACTES.get(p['langue_actes'], '—')),
            e(LANGUES_ACTES.get(p['langue_client'], '—')), e(dates))
        bloc_manq = ''
        if manq:
            bloc_manq = ('<div class="ax-alert" role="status" data-p120-manquants="%s"><p>À compléter (jamais déduit de la langue ni de l’adresse) :</p>'
                         '<ul>%s</ul></div>') % (e(','.join(x['champ'] for x in manq), quote=True),
                                                 ''.join('<li>%s</li>' % e(x['question']) for x in manq))
        bloc_alertes = ''.join('<p class="ax-alert" role="alert" data-p120-alerte>%s</p>' % e(x) for x in alertes)
        formulaire = ''
        if a.role in ('administrateur', 'avocat'):
            coches = ''.join('<label class="ax-check"><input type="checkbox" name="droits.%s"%s> %s</label>' % (
                e(k, quote=True), ' checked' if k in p['droits'] else '', e(v)) for k, v in DROITS_DOSSIER.items())
            provinces = dict((k, v[0]) for k, v in I.PROVINCES.items())
            formulaire = ('<details class="p120-details"%s><summary class="ax-btn ghost">Compléter le profil du dossier</summary>'
                          '<form class="d97-form d98-form p120-dossier" data-d97-api="%s" data-d97-apres="recharger" novalidate>'
                          '<input type="hidden" name="cle" value="%s"><input type="hidden" name="version" value="%d">%s%s%s'
                          '<fieldset><legend>Droits applicables (plusieurs possibles)</legend><div class="p120-droits">%s</div>'
                          '<span class="d97-erreur" data-erreur="droits" role="alert"></span>%s</fieldset>'
                          '<fieldset><legend>Juridiction</legend><label class="ax-check"><input type="checkbox" name="sans_juridiction"%s> Sans juridiction '
                          '(dossier de conseil)</label><div class="d98-grille">%s%s%s</div></fieldset>'
                          '<fieldset><legend>Matière et procédure</legend><div class="d98-grille">%s%s</div></fieldset>'
                          '<fieldset><legend>Langues</legend><div class="d98-grille">%s%s</div></fieldset>'
                          '<fieldset><legend>Dates servant à choisir la version des textes</legend><div class="d98-grille">%s</div></fieldset>'
                          '<fieldset><legend>Client : coordonnées et identifiants</legend><div class="d98-grille">%s%s%s%s</div>%s</fieldset>'
                          '<div class="d98-actions"><button class="ax-btn" type="submit">Enregistrer le profil du dossier</button>'
                          '<span class="d97-statut" role="status" aria-live="polite"></span></div></form></details>') % (
                ' open' if manq else '', e(PREFIXE + 'profil-dossier/' + quote(mid, safe=''), quote=True), secrets.token_hex(12), p['version'],
                _datalist('p120-districts', DISTRICTS_QC), _datalist('p120-matieres', MATIERES), _datalist('p120-procedures', TYPES_PROCEDURE),
                coches, _champ('Précision (autre droit)', 'droits_precision', p['droits_precision']), ' checked' if p['sans_juridiction'] else '',
                _select('Province ou pays de la juridiction', 'territoire', _opt(TERRITOIRES, p['territoire'], 'À préciser')),
                _champ('Juridiction (tribunal)', 'juridiction', p['juridiction']),
                _champ('District judiciaire', 'district', p['district'], 'Suggestions : districts du Québec ; texte libre accepté.', liste='p120-districts'),
                _champ('Matière', 'matiere', p['matiere'], liste='p120-matieres'),
                _champ('Type de procédure', 'type_procedure', p['type_procedure'], 'Terme repris tel quel, jamais renommé.', liste='p120-procedures'),
                _select('Langue des actes', 'langue_actes', _opt(LANGUES_ACTES, p['langue_actes'], 'À préciser')),
                _select('Langue des échanges avec le client', 'langue_client', _opt(LANGUES_ACTES, p['langue_client'], 'À préciser')),
                ''.join(_champ(lib, k, p[k], type_='date', maxi=10) for k, lib in DATES),
                _select('Pays de l’adresse du client', 'client_pays', _opt(PAYS_CLIENT, p['client_pays'], 'À préciser')),
                _select('Province', 'client_province', _opt(provinces, p['client_province'], '—')),
                _champ('Code postal', 'client_code_postal', p['client_code_postal'], 'Contrôlé selon le pays de l’adresse.', maxi=12),
                _champ('Téléphone', 'client_telephone', p['client_telephone'], maxi=30, attrs=' inputmode="tel"'),
                _lignes_identifiants(p['client_identifiants']))
        return ('<section class="d79-card p120-carte" id="profil56120-dossier" aria-labelledby="p120-dossier-t"><div class="d79-card-head">'
                '<h2 id="p120-dossier-t">Profil territorial du dossier</h2></div>%s%s%s<p class="ax-muted">Ces champs sont saisis par l’avocat : aucun '
                'n’est rempli d’après la langue, l’adresse ou le droit du cabinet. L’assistant demande ceux qui manquent.</p>%s</section>') % (
            resume, bloc_alertes, bloc_manq, formulaire)
    except Exception:   # noqa: BLE001
        return ''

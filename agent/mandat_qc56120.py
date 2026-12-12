"""5.6.120 (lot QB, cahier Québec § 15.8 et § 10) : ouverture de mandat d'un dossier québécois, vérification d'identité, conflits d'intérêts
et cloisonnement. Aucune reprise du processus français.

**Mandat** (table additive ``mandat_qc56120``, une ligne par dossier) : client, **représentant autorisé** (qualité et preuve du pouvoir) et
**tiers concerné**, parties adverses connues ; périmètre du mandat (mandat à portée limitée, inclus, exclus) ; conditions et honoraires
(mode, taux, forfait, avance demandée, convention écrite, intérêts convenus par écrit : Code de déontologie des avocats, art. 99 à 104).
Rien n'est calculé ni facturé ici ; rien n'est déduit de la langue ni de l'adresse.

**Pièces d'identité et informations financières** (table ``mandat_qc56120_sensibles``) : droits d'accès PROPRES (avocat ou administrateur
qui voit le dossier ; un assistant ne voit que le nombre d'éléments), chaque consultation et chaque inscription journalisées
(``mandat_qc56120_acces``), durée de conservation propre à chaque élément (règle affichée, échéance fixée à la fermeture du dossier),
**aucune purge automatique** : à l'échéance, l'avocat décide. Aucun numéro complet n'est conservé (quatre derniers caractères au plus) ;
la copie de la pièce reste un fichier du dossier.

**Conflits** (Code de déontologie, art. 71 à 89) : recherche ``conflicts500`` sur toutes les parties du mandat dans tout le cabinet (anciens
dossiers compris), formes juridiques québécoises ignorées (inc., ltée, S.E.N.C., S.E.N.C.R.L.) ; décision et **consentement** (art. 74)
tracés (``mandat_qc56120_conflits``) ; **cloisonnement** (art. 75) : restriction d'accès d'un compte à un dossier, appliquée par la garde
commune (``membres5650.hidden_for``, fichier ``cloisonnement56120.json`` du répertoire d'état), journalisée, levée motivée ; rien n'est
supprimé. Un administrateur ne peut pas être cloisonné (il garde tous les accès) : on lui retire d'abord ce rôle.
"""
from datetime import date, datetime, timezone as _tz
import json
import os
from pathlib import Path
import re
import uuid

from .common import Stop

CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')
ROLES = ('administrateur', 'avocat', 'assistant')
VALIDEURS = ('administrateur', 'avocat')
ACCES_SENSIBLES = ('administrateur', 'avocat')
FICHIER_CLOISONNEMENT = 'cloisonnement56120.json'
MODES_HONORAIRES = {'horaire': 'Taux horaire', 'forfait': 'Forfait', 'mixte': 'Taux horaire et forfait', 'autre': 'Autre (à préciser)'}
METHODES_IDENTITE = {'piece_photo': 'Pièce d’identité avec photo délivrée par une autorité, examinée par l’avocat',
                     'source_fiable': 'Autre document de source fiable et indépendante',
                     'registre_entreprise': 'Personne morale : registre des entreprises consulté par l’avocat (REQ, Corporations Canada)'}
CATEGORIES = {'identite': 'Vérification de l’identité', 'financier': 'Information financière (provenance des fonds, modalités de paiement)'}
CONSERVATION = {'identite': 'Au moins 7 ans après la fermeture du dossier (Règlement sur la comptabilité et les normes d’exercice professionnel des '
                            'avocats, RLRQ c B-1, r 5, art. 18) — durée propre aux copies de pièces d’identité à confirmer',
                'financier': 'Au moins 7 ans après la fermeture du dossier (RLRQ c B-1, r 5, art. 31) — à confirmer'}
PERSONNES = {'client': 'Client', 'representant': 'Représentant autorisé', 'tiers': 'Tiers concerné'}
DECISIONS = {'accepter': 'Poursuivre : résultat examiné', 'decliner': 'Décliner le mandat', 'a_etudier': 'À étudier encore'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS mandat_qc56120(matter TEXT PRIMARY KEY, data_json TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL DEFAULT 1,
  modifie_par TEXT NOT NULL DEFAULT '', modifie_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS mandat_qc56120_sensibles(id TEXT PRIMARY KEY, matter TEXT NOT NULL, cle TEXT NOT NULL, categorie TEXT NOT NULL, personne TEXT NOT NULL,
  personne_nom TEXT NOT NULL DEFAULT '', methode TEXT NOT NULL DEFAULT '', document_type TEXT NOT NULL DEFAULT '', reference_partielle TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '', piece TEXT NOT NULL DEFAULT '', date_verification TEXT NOT NULL DEFAULT '', verifie_par TEXT NOT NULL,
  conservation_regle TEXT NOT NULL, conservation_echeance TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, UNIQUE(matter, cle));
CREATE INDEX IF NOT EXISTS mandat_qc56120_sensibles_m ON mandat_qc56120_sensibles(matter);
CREATE TABLE IF NOT EXISTS mandat_qc56120_acces(id INTEGER PRIMARY KEY AUTOINCREMENT, matter TEXT NOT NULL, element TEXT NOT NULL DEFAULT '', action TEXT NOT NULL,
  acteur TEXT NOT NULL, role TEXT NOT NULL, quand TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS mandat_qc56120_conflits(id TEXT PRIMARY KEY, matter TEXT NOT NULL, cle TEXT NOT NULL, verification TEXT NOT NULL, statut TEXT NOT NULL,
  decision TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', consentement TEXT NOT NULL DEFAULT '', piece_consentement TEXT NOT NULL DEFAULT '',
  par TEXT NOT NULL DEFAULT '', le TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, UNIQUE(matter, cle));
CREATE TABLE IF NOT EXISTS cloisonnement56120(id TEXT PRIMARY KEY, matter TEXT NOT NULL, compte TEXT NOT NULL, motif TEXT NOT NULL, pose_par TEXT NOT NULL,
  pose_le TEXT NOT NULL, actif INTEGER NOT NULL DEFAULT 1, leve_par TEXT NOT NULL DEFAULT '', leve_le TEXT NOT NULL DEFAULT '', motif_levee TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS cloisonnement56120_m ON cloisonnement56120(matter, actif);
'''
EXPORT = (('dossiers', 'ouverture_de_mandat_quebec', 'mandat_qc56120', 'desk.sqlite3', 'matter'),
          ('dossiers', 'identite_et_informations_financieres_quebec', 'mandat_qc56120_sensibles', 'desk.sqlite3', 'matter'),
          ('dossiers', 'journal_des_acces_aux_informations_sensibles', 'mandat_qc56120_acces', 'desk.sqlite3', 'matter'),
          ('dossiers', 'verifications_de_conflits_et_consentements_quebec', 'mandat_qc56120_conflits', 'desk.sqlite3', 'matter'),
          ('dossiers', 'cloisonnements', 'cloisonnement56120', 'desk.sqlite3', 'matter'))

MESSAGES = {
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'validation_avocat_requise': 'Cette action est réservée à un avocat ou à un administrateur.',
    'acces_sensible_refuse': 'Les pièces d’identité et informations financières sont réservées aux avocats et administrateurs qui voient ce dossier.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'version_perimee': 'Le mandat a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'champs_invalides': 'Certains champs sont à corriger : voyez les messages sous les champs. Rien n’a été enregistré.',
    'client_requis': 'Indiquez le client du mandat.',
    'categorie_invalide': 'Choisissez « vérification de l’identité » ou « information financière ».',
    'personne_invalide': 'Choisissez la personne concernée : client, représentant autorisé ou tiers concerné.',
    'methode_requise': 'Indiquez la méthode de vérification de l’identité.',
    'numero_complet_refuse': 'Aucun numéro complet n’est conservé : indiquez au plus les quatre derniers caractères, et rangez la copie de la pièce dans le '
                             'dossier.',
    'description_requise': 'Décrivez l’information financière (sans numéro de compte).',
    'aucune_partie': 'Renseignez d’abord le client et les autres parties du mandat.',
    'verification_introuvable': 'Vérification des conflits introuvable pour ce dossier.',
    'decision_invalide': 'Choisissez une décision : poursuivre, décliner ou étudier encore.',
    'motif_decision_requis': 'Un rapprochement a été trouvé : expliquez votre décision (dix caractères au moins).',
    'consentement_requis': 'Un conflit potentiel a été signalé : pour poursuivre, indiquez le consentement obtenu (qui, comment, quand) et sa pièce.',
    'compte_requis': 'Indiquez le compte à cloisonner.',
    'administrateur_non_cloisonnable': 'Un administrateur garde tous les accès : retirez-lui d’abord le rôle d’administrateur pour le cloisonner.',
    'cloisonnement_soi_meme': 'Vous ne pouvez pas vous cloisonner vous-même : demandez-le à un autre avocat ou à l’administrateur.',
    'motif_obligatoire': 'Indiquez un motif (trois caractères au moins).',
    'cloisonnement_introuvable': 'Cloisonnement introuvable ou déjà levé.',
    'controle_acces_indisponible': 'Registre des cloisonnements illisible : l’accès est refusé par prudence. Prévenez l’administrateur.',
}

_PRETS = set()
_CACHE_FICHIER = {}


class Refus(Stop):
    def __init__(self, code, champs=None):
        super().__init__(code)
        self.champs = champs or {}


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


def _acteur(acteur):
    from .acces5697 import acteur_de
    return acteur_de(acteur)


def _dossier(desk, a, matter_id):
    from .juridiction56120 import _acces_dossier
    return _acces_dossier(desk, a.compte, a.role, matter_id)


def _texte(v, maxi=200):
    return re.sub(r'\s+', ' ', str(v if v is not None else '')).strip()[:maxi]


def _oui(v):
    return v is True or str(v).lower() in ('1', 'true', 'on', 'oui')


def _cle(data):
    cle = str(data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('cle_requise')
    return cle


# ------------------------------------------------------------------------------------------------ mandat
VIDE = {'client': '', 'client_type': '', 'representant': '', 'representant_qualite': '', 'representant_preuve': '', 'tiers': '', 'tiers_lien': '',
        'adverses': '', 'portee_limitee': False, 'perimetre': '', 'exclusions': '', 'mode_honoraires': '', 'taux': '', 'forfait': '', 'avance': '',
        'convention_piece': '', 'interets_ecrits': False, 'interets_taux': '', 'conditions': ''}


def mandat(desk, matter_id):
    """Mandat enregistré du dossier (copie ; valeurs vides si rien n'est saisi) avec sa ``version``. Ne lève jamais."""
    out = dict(VIDE)
    try:
        row = desk.db.execute('SELECT data_json, version FROM mandat_qc56120 WHERE matter=?', (str(matter_id),)).fetchone()
    except Exception:   # noqa: BLE001 — table absente : mandat vide
        row = None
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


def enregistrer_mandat(desk, acteur, matter_id, data):
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    cle = _cle(data)
    row = desk.db.execute('SELECT version, cle FROM mandat_qc56120 WHERE matter=?', (mid,)).fetchone()
    if row and row['cle'] == cle:
        return {**mandat(desk, mid), 'message': 'Mandat enregistré.'}
    version = int(row['version']) if row else 0
    try:
        attendue = int(data.get('version', version))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != version:
        raise Stop('version_perimee')
    err, v = {}, {}
    for k, defaut in VIDE.items():
        if isinstance(defaut, bool):
            v[k] = _oui(data.get(k))
        else:
            v[k] = _texte(data.get(k), 2000 if k in ('perimetre', 'exclusions', 'conditions', 'adverses') else 200)
    if not v['client']:
        err['client'] = MESSAGES['client_requis']
    if v['mode_honoraires'] and v['mode_honoraires'] not in MODES_HONORAIRES:
        err['mode_honoraires'] = 'Mode inconnu.'
    if v['representant'] and not v['representant_qualite']:
        err['representant_qualite'] = 'Indiquez la qualité du représentant autorisé (mandataire, administrateur, tuteur…).'
    if v['portee_limitee'] and not v['perimetre']:
        err['perimetre'] = 'Mandat à portée limitée : décrivez précisément les services inclus.'
    if v['interets_ecrits'] and not v['interets_taux']:
        err['interets_taux'] = 'Intérêts convenus par écrit : indiquez le taux (Code de déontologie, art. 103).'
    if err:
        raise Refus('champs_invalides', err)
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('INSERT OR REPLACE INTO mandat_qc56120(matter, data_json, version, modifie_par, modifie_le, cle) VALUES(?,?,?,?,?,?)',
                    (mid, json.dumps(v, ensure_ascii=False), version + 1, a.compte, _maintenant(), cle))
    desk.db.commit()
    desk.audit('mandat_qc56120', {'matter': mid, 'rubriques': sorted(k for k in v if v[k]), 'owner': a.compte})
    return {**mandat(desk, mid), 'message': 'Mandat enregistré. Vérifiez maintenant les conflits d’intérêts.'}


def manquants(desk, matter_id):
    """Ce qui manque à l'ouverture du mandat (rien n'est rempli d'office)."""
    m = mandat(desk, matter_id)
    out = []
    if not m['client']:
        out.append('Client du mandat')
    if not m['perimetre']:
        out.append('Périmètre du mandat (services inclus)')
    if not m['mode_honoraires']:
        out.append('Conditions et honoraires')
    if not sensibles_compte(desk, matter_id).get('identite'):
        out.append('Vérification de l’identité du client')
    if not derniere_verification(desk, matter_id):
        out.append('Vérification des conflits d’intérêts')
    return out


# ------------------------------------------------------------------------------------------------ informations sensibles
def _journal_acces(desk, mid, element, action, a):
    desk.db.execute('INSERT INTO mandat_qc56120_acces(matter, element, action, acteur, role, quand) VALUES(?,?,?,?,?,?)',
                    (mid, element, action, a.compte, a.role, _maintenant()))


def _garde_sensible(a):
    if a.role not in ACCES_SENSIBLES:
        raise Stop('acces_sensible_refuse')


def sensibles_compte(desk, matter_id):
    """Nombre d'éléments par catégorie (affichable à tout rôle qui voit le dossier : aucun contenu)."""
    try:
        return {r[0]: r[1] for r in desk.db.execute('SELECT categorie, COUNT(*) FROM mandat_qc56120_sensibles WHERE matter=? GROUP BY categorie',
                                                     (str(matter_id),))}
    except Exception:   # noqa: BLE001
        return {}


def ajouter_sensible(desk, acteur, matter_id, data):
    a = _acteur(acteur)
    _garde_sensible(a)
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    cle = _cle(data)
    row = desk.db.execute('SELECT id FROM mandat_qc56120_sensibles WHERE matter=? AND cle=?', (mid, cle)).fetchone()
    if row:
        return {'id': row['id'], 'rejoue': True, 'message': 'Élément déjà enregistré.'}
    categorie, personne = str(data.get('categorie') or ''), str(data.get('personne') or '')
    if categorie not in CATEGORIES:
        raise Stop('categorie_invalide')
    if personne not in PERSONNES:
        raise Stop('personne_invalide')
    ref = re.sub(r'\s+', '', str(data.get('reference_partielle') or ''))
    if len(ref) > 4:
        raise Stop('numero_complet_refuse')
    description = _texte(data.get('description'), 500)
    if re.search(r'\d{6,}', re.sub(r'[\s-]', '', description)):
        raise Stop('numero_complet_refuse')
    methode = str(data.get('methode') or '')
    if categorie == 'identite' and methode not in METHODES_IDENTITE:
        raise Stop('methode_requise')
    if categorie == 'financier' and not description:
        raise Stop('description_requise')
    jour = str(data.get('date_verification') or '').strip()[:10] or date.today().isoformat()
    try:
        date.fromisoformat(jour)
    except ValueError:
        raise Refus('champs_invalides', {'date_verification': 'Date attendue au format AAAA-MM-JJ.'}) from None
    ident = 'sq-' + uuid.uuid4().hex[:20]
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('INSERT INTO mandat_qc56120_sensibles(id,matter,cle,categorie,personne,personne_nom,methode,document_type,reference_partielle,description,piece,'
                    'date_verification,verifie_par,conservation_regle,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, mid, cle, categorie, personne, _texte(data.get('personne_nom'), 160), methode if categorie == 'identite' else '',
                     _texte(data.get('document_type'), 120), ref, description, _texte(data.get('piece'), 400), jour, a.compte, CONSERVATION[categorie],
                     _maintenant()))
    _journal_acces(desk, mid, ident, 'inscription', a)
    desk.db.commit()
    desk.audit('mandat_qc56120_sensible', {'matter': mid, 'categorie': categorie, 'personne': personne, 'owner': a.compte})
    return {'id': ident, 'rejoue': False, 'message': '%s enregistrée. Conservation : %s. Aucune suppression automatique.' % (CATEGORIES[categorie], CONSERVATION[categorie])}


def lire_sensibles(desk, acteur, matter_id):
    """Consultation journalisée (une ligne par consultation) des pièces d'identité et informations financières du dossier."""
    a = _acteur(acteur)
    _garde_sensible(a)
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    lignes = [dict(r) for r in desk.db.execute('SELECT * FROM mandat_qc56120_sensibles WHERE matter=? ORDER BY cree_le', (mid,))]
    _journal_acces(desk, mid, '', 'consultation', a)
    desk.db.commit()
    resume = '; '.join('%s — %s%s : %s, %s le %s par %s' % (
        CATEGORIES[x['categorie']], PERSONNES.get(x['personne'], x['personne']), (' (%s)' % x['personne_nom']) if x['personne_nom'] else '',
        METHODES_IDENTITE.get(x['methode'], x['description'] or x['document_type']), ('pièce %s' % x['piece']) if x['piece'] else 'sans pièce',
        x['date_verification'], x['verifie_par']) for x in lignes)
    return {'elements': lignes, 'message': ('Consultation journalisée. ' + resume) if lignes else 'Consultation journalisée : aucun élément enregistré.'}


def journal_acces(desk, acteur, matter_id):
    a = _acteur(acteur)
    _garde_sensible(a)
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    return [dict(r) for r in desk.db.execute('SELECT * FROM mandat_qc56120_acces WHERE matter=? ORDER BY id DESC LIMIT 200', (mid,))]


# ------------------------------------------------------------------------------------------------ conflits (art. 71 à 89)
def parties_du_mandat(desk, matter_id):
    m = mandat(desk, matter_id)
    parties = []
    if m['client']:
        parties.append({'name': m['client'], 'role': 'client'})
    if m['representant']:
        parties.append({'name': m['representant'], 'role': 'tiers'})
    if m['tiers']:
        parties.append({'name': m['tiers'], 'role': 'tiers'})
    for nom in re.split(r'[;\n]+', m['adverses'] or ''):
        if nom.strip():
            parties.append({'name': nom.strip(), 'role': 'adverse'})
    return parties


def verifier_conflits(desk, acteur, matter_id, data):
    """Recherche sur toutes les parties du mandat dans tout le cabinet (``conflicts500``) ; résultat conservé, sans décision."""
    from . import conflicts500
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    cle = _cle(data)
    row = desk.db.execute('SELECT * FROM mandat_qc56120_conflits WHERE matter=? AND cle=?', (mid, cle)).fetchone()
    if row:
        return {**dict(row), 'rejoue': True}
    parties = parties_du_mandat(desk, mid)
    if not parties:
        raise Stop('aucune_partie')
    res = conflicts500.check(desk, parties, mid, trigger='ouverture_mandat_qc56120')
    ident = 'cq-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT INTO mandat_qc56120_conflits(id, matter, cle, verification, statut, cree_le) VALUES(?,?,?,?,?,?)',
                    (ident, mid, cle, res['id'], res['status'], _maintenant()))
    desk.db.commit()
    return {'id': ident, 'verification': res['id'], 'statut': res['status'], 'resume': res['result']['summary'], 'rapprochements': res['result']['matches'],
            'limites': res['result']['limits'], 'message': res['result']['summary']}


def derniere_verification(desk, matter_id):
    try:
        row = desk.db.execute('SELECT * FROM mandat_qc56120_conflits WHERE matter=? ORDER BY cree_le DESC LIMIT 1', (str(matter_id),)).fetchone()
    except Exception:   # noqa: BLE001
        return None
    return dict(row) if row else None


def decider_conflits(desk, acteur, matter_id, data):
    """Décision de l'avocat sur la vérification, avec le CONSENTEMENT (art. 74) tracé quand un conflit potentiel a été signalé."""
    from . import conflicts500
    a = _acteur(acteur)
    if a.role not in VALIDEURS:
        raise Stop('validation_avocat_requise')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    row = desk.db.execute('SELECT * FROM mandat_qc56120_conflits WHERE id=? AND matter=?', (str(data.get('id') or ''), mid)).fetchone()
    if not row:
        raise Stop('verification_introuvable')
    decision = str(data.get('decision') or '')
    if decision not in DECISIONS:
        raise Stop('decision_invalide')
    note = _texte(data.get('note'), 500)
    consentement, piece = _texte(data.get('consentement'), 500), _texte(data.get('piece_consentement'), 400)
    rapport = conflicts500.get(desk, row['verification'], log=False)
    potentiel = any(m['risk'] == 'conflit_potentiel' for m in rapport['result']['matches'])
    if decision == 'accepter' and potentiel and (len(consentement) < 10 or not piece):
        raise Stop('consentement_requis')
    if rapport['status'] != 'aucun_resultat' and decision in ('accepter', 'decliner') and len(note) < 10:
        raise Stop('motif_decision_requis')
    from .pause5629 import checkpoint
    checkpoint(desk)
    conflicts500.decide(desk, row['verification'], decision, note)
    desk.db.execute('UPDATE mandat_qc56120_conflits SET decision=?, note=?, consentement=?, piece_consentement=?, par=?, le=? WHERE id=?',
                    (decision, note, consentement, piece, a.compte, _maintenant(), row['id']))
    desk.db.commit()
    desk.audit('mandat_qc56120_conflits', {'matter': mid, 'verification': row['verification'], 'decision': decision, 'consentement': bool(consentement),
                                           'owner': a.compte})
    return {'id': row['id'], 'decision': decision, 'message': 'Décision enregistrée : %s.%s' % (DECISIONS[decision], ' Consentement tracé.' if consentement else '')}


# ------------------------------------------------------------------------------------------------ cloisonnement (art. 75)
def _chemin(state_dir):
    return Path(str(state_dir)) / FICHIER_CLOISONNEMENT


def lire_fichier(state_dir):
    """{dossier: [comptes exclus]} ; fichier absent : aucun cloisonnement ; fichier illisible : ``Stop`` (refus par prudence)."""
    if not state_dir:
        return {}
    p = _chemin(state_dir)
    try:
        st = p.stat()
    except FileNotFoundError:
        return {}
    except OSError:
        raise Stop('controle_acces_indisponible') from None
    signature = (str(p), st.st_size, st.st_mtime_ns)
    if _CACHE_FICHIER.get('sig') == signature:
        return _CACHE_FICHIER['data']
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not all(isinstance(v, list) for v in data.values()):
            raise ValueError
    except (OSError, ValueError):
        raise Stop('controle_acces_indisponible') from None
    _CACHE_FICHIER.update(sig=signature, data=data)
    return data


def exclus_pour(state_dir, compte):
    """Dossiers dont ``compte`` est exclu par cloisonnement (appelé par ``membres5650.hidden_for``)."""
    data = lire_fichier(state_dir)
    compte = str(compte or '')
    return frozenset(m for m, comptes in data.items() if compte in comptes)


def _ecrire_fichier(desk):
    state_dir = desk.c['state_dir']
    data = {}
    for r in desk.db.execute('SELECT matter, compte FROM cloisonnement56120 WHERE actif=1 ORDER BY matter, compte'):
        data.setdefault(r['matter'], []).append(r['compte'])
    p = _chemin(state_dir)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding='utf-8')
    os.replace(tmp, p)
    _CACHE_FICHIER.clear()


def _role_du_compte(desk, compte):
    try:
        from .audiences5688 import role_of
        return role_of(desk, compte)
    except Exception:   # noqa: BLE001
        return ''


def cloisonner(desk, acteur, matter_id, data):
    a = _acteur(acteur)
    if a.role not in VALIDEURS:
        raise Stop('validation_avocat_requise')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    compte = _texte(data.get('compte'), 120)
    if not compte:
        raise Stop('compte_requis')
    if compte == a.compte:
        raise Stop('cloisonnement_soi_meme')
    if compte == 'cabinet' or _role_du_compte(desk, compte) == 'administrateur':
        raise Stop('administrateur_non_cloisonnable')
    motif = _texte(data.get('motif'), 500)
    if len(motif) < 3:
        raise Stop('motif_obligatoire')
    if desk.db.execute('SELECT 1 FROM cloisonnement56120 WHERE matter=? AND compte=? AND actif=1', (mid, compte)).fetchone():
        return {'message': 'Ce compte est déjà cloisonné pour ce dossier.'}
    from .pause5629 import checkpoint
    checkpoint(desk)
    ident = 'cl-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT INTO cloisonnement56120(id, matter, compte, motif, pose_par, pose_le) VALUES(?,?,?,?,?,?)',
                    (ident, mid, compte, motif, a.compte, _maintenant()))
    desk.db.commit()
    _ecrire_fichier(desk)
    desk.audit('cloisonnement56120_pose', {'matter': mid, 'compte': compte, 'motif': motif, 'owner': a.compte})
    return {'id': ident, 'message': 'Cloisonnement posé : %s n’a plus accès à ce dossier (Code de déontologie, art. 75). Journalisé.' % compte}


def lever(desk, acteur, matter_id, data):
    a = _acteur(acteur)
    if a.role not in VALIDEURS:
        raise Stop('validation_avocat_requise')
    ensure_schema(desk)
    mid = _dossier(desk, a, matter_id)
    row = desk.db.execute('SELECT * FROM cloisonnement56120 WHERE id=? AND matter=? AND actif=1', (str(data.get('id') or ''), mid)).fetchone()
    if not row:
        raise Stop('cloisonnement_introuvable')
    motif = _texte(data.get('motif'), 500)
    if len(motif) < 3:
        raise Stop('motif_obligatoire')
    from .pause5629 import checkpoint
    checkpoint(desk)
    desk.db.execute('UPDATE cloisonnement56120 SET actif=0, leve_par=?, leve_le=?, motif_levee=? WHERE id=?', (a.compte, _maintenant(), motif, row['id']))
    desk.db.commit()
    _ecrire_fichier(desk)
    desk.audit('cloisonnement56120_leve', {'matter': mid, 'compte': row['compte'], 'motif': motif, 'owner': a.compte})
    return {'id': row['id'], 'message': 'Cloisonnement levé (motif conservé).'}


def cloisonnements(desk, matter_id, tous=False):
    try:
        sql = 'SELECT * FROM cloisonnement56120 WHERE matter=?' + ('' if tous else ' AND actif=1') + ' ORDER BY pose_le DESC'
        return [dict(r) for r in desk.db.execute(sql, (str(matter_id),))]
    except Exception:   # noqa: BLE001
        return []

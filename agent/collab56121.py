"""5.6.121 (lot CO, cahier § 9.6) : collaboration interne d'un cabinet de 1 à 5 avocats.

- **Coédition et verrou visible** : un document ouvert en modification dans OnlyOffice ou Collabora (``office440.open_document``) pose un
  verrou par document : qui l'édite, depuis quand, avec qui (coédition). Le verrou se libère par son auteur ou par l'administrateur, et à la
  fermeture du document (rappel 2 ou 4 du serveur de documents). Réglage « verrou exclusif » (désactivé par défaut) : un autre membre ouvre
  alors le document en lecture seule tant que le verrou est posé. Aucune ligne n'est supprimée : un verrou libéré reste au journal.
- **Validation à plusieurs niveaux** : circuit réglable par type d'acte (par exemple collaborateur → associé) ; demande de validation d'une
  version EXACTE (empreinte SHA-256 d'un document du dossier, ou d'un texte) ; commentaires rattachés à un passage ; chaque décision est
  tracée (qui, quand, rôle, version). **Contrôle commun des envois au client** (``exiger_validation``, ``controle_message``,
  ``controle_depot``) branché là où les envois partent : brouillons de courriel déposés (IMAP, Gmail), publication et réponses dans l'espace
  client, envoi en signature à d'autres signataires, partage avec le client. Il est INACTIF tant qu'aucun circuit n'est réglé.
- **Répartition et suivi de la charge** : dossiers, tâches, échéances à venir et temps validé de la semaine par personne, alertes de
  surcharge (seuils réglables), réaffectation en un geste (tout ou rien, journalisée) par l'administrateur ou un associé désigné.

Droits relus côté serveur à chaque action : rôle et droits du compte (``membres5650``), dossiers réservés et délégations à un confrère
(``acces5697`` / ``membres5650.hidden_for`` : un confrère désigné n'a jamais accès à ces routes, ``situation56120.route_permise``). Même refus
neutre (404) pour un dossier absent ou réservé. Aucun service extérieur n'est contacté.
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import secrets
import sqlite3
import threading

from .common import Stop

PREFIXE = 'm56121/collab/'
PAGE = '/repartition'
DESK = 'desk.sqlite3'
CANAUX = (('courriel', 'Brouillons de courriel déposés'), ('espace_client', 'Publications et réponses dans l’espace client'),
          ('signature', 'Envois en signature à d’autres signataires'), ('partage', 'Partages avec le client'))
PERIMETRES = (('clients', 'Seulement les courriels adressés à un client d’un dossier'), ('tous', 'Tous les courriels déposés'))
QUI = (('associe', 'Associé'), ('avocat', 'Avocat'))
TYPES_SUGGERES = (('conclusions', 'Conclusions'), ('consultation', 'Consultation'), ('courrier_client', 'Courrier au client'), ('contrat', 'Contrat'),
                  ('autre', 'Autre acte'))
ETATS = {'en_cours': 'En attente de validation', 'validee': 'Validée', 'refusee': 'Refusée', 'retiree': 'Retirée'}
SEUILS = (('dossiers', 'Dossiers suivis', 30), ('taches', 'Tâches ouvertes', 25), ('echeances', 'Échéances dans les 7 jours', 8),
          ('heures', 'Heures validées dans la semaine', 45))
DEFAUT = {'canaux': {k: True for k, _ in CANAUX}, 'perimetre_courriel': 'clients', 'verrou_exclusif': False, 'associes': [],
          'seuils': {k: v for k, _, v in SEUILS}}
MAX_TEXTE = 100_000
MAX_MESSAGE = 4000
MAX_NIVEAUX = 4
MAX_CORPS = 220_000
ABANDON_HEURES = 12            # verrou sans signe depuis 12 h : signalé « peut-être abandonné », jamais retiré tout seul
EXTENSIONS_TEXTE = ('.docx', '.txt', '.md', '.csv')
IDENT = re.compile(r'^[a-z0-9]{6,40}$')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,120}$')
TYPE = re.compile(r'^[a-z][a-z0-9_]{1,39}$')

MESSAGES = {
    'collab56121_validation_requise': 'Rien ne part au client sans validation : demandez la validation de cette version exacte dans l’onglet '
                                      '« Équipe » du dossier. Rien n’a été envoyé.',
    'collab56121_validation_incomplete': 'La validation de cette version n’est pas terminée : le dernier niveau du circuit n’a pas encore validé. '
                                         'Rien n’a été envoyé.',
    'collab56121_controle_indisponible': 'Contrôle des validations indisponible : par prudence, rien n’a été envoyé. Réessayez dans un instant.',
    'collab56121_introuvable': 'Élément introuvable, ou vous n’y avez pas accès.',
    'collab56121_role': 'Cette action est réservée à l’administrateur ou à un associé désigné.',
    'collab56121_role_admin': 'Réglage réservé à l’administrateur du cabinet.',
    'collab56121_droit_valider': 'Votre compte n’a pas le droit « Valider les décisions et les productions ».',
    'collab56121_pas_votre_niveau': 'Ce niveau de validation revient à une autre personne du circuit.',
    'collab56121_auto_validation': 'Vous avez demandé cette validation : une autre personne du circuit doit la donner.',
    'collab56121_deja_valide_par_vous': 'Vous avez déjà validé un niveau de cette demande : le niveau suivant revient à une autre personne.',
    'collab56121_demande_close': 'Cette demande n’est plus en attente (validée, refusée ou retirée).',
    'collab56121_version_modifiee': 'Le document a changé depuis la demande : la version affichée n’est plus la version exacte. Demandez une '
                                    'nouvelle validation.',
    'collab56121_version_attendue': 'La version validée doit être celle affichée : actualisez la page.',
    'collab56121_conflit': 'L’élément a changé entre-temps : actualisez la page. Rien n’a été modifié.',
    'collab56121_circuit_absent': 'Aucun circuit de validation n’est réglé pour ce type d’acte : l’administrateur le règle dans « Répartition et charge ».',
    'collab56121_circuit_invalide': 'Circuit invalide : un libellé, puis 1 à 4 niveaux (associé, avocat ou un compte précis).',
    'collab56121_type_invalide': 'Type d’acte invalide : lettres minuscules, chiffres et tirets bas (2 à 40 caractères).',
    'collab56121_titre_invalide': 'Indiquez un titre (1 à 200 caractères, sur une ligne).',
    'collab56121_texte_invalide': 'Texte vide ou trop long (100 000 caractères au plus).',
    'collab56121_message_invalide': 'Message vide ou trop long (4 000 caractères au plus).',
    'collab56121_document_invalide': 'Choisissez un document de ce dossier.',
    'collab56121_document_illisible': 'Document illisible dans le stockage du cabinet : rien n’a été demandé.',
    'collab56121_passage_invalide': 'Le passage cité ne correspond pas à la version affichée : sélectionnez-le de nouveau.',
    'collab56121_motif_requis': 'Indiquez le motif du refus (5 caractères au moins).',
    'collab56121_reglage_invalide': 'Réglage invalide.',
    'collab56121_seuil_invalide': 'Seuil invalide : un nombre entier entre 1 et 500.',
    'collab56121_compte_inconnu': 'Ce compte n’existe pas ou n’est pas actif dans le cabinet.',
    'collab56121_destinataire_sans_acces': 'La personne choisie n’a pas accès à l’un de ces dossiers : rien n’a été réaffecté.',
    'collab56121_rien_a_reaffecter': 'Choisissez au moins un dossier ou une tâche à réaffecter.',
    'collab56121_meme_personne': 'Choisissez une autre personne que l’actuelle.',
    'collab56121_verrou_autre': 'Ce verrou a été posé par une autre personne : seuls son auteur et l’administrateur le libèrent.',
    'collab56121_verrou_libre': 'Ce document n’est plus verrouillé.',
    'collab56121_cle_requise': 'Demande incomplète : rechargez la page.',
    'collab56121_cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.',
    'collab56121_requete_trop_longue': 'Demande trop longue.',
    'collab56121_route': 'Action inconnue.',
}
STATUTS = {'collab56121_introuvable': '404 Not Found', 'collab56121_route': '404 Not Found', 'collab56121_role': '403 Forbidden',
           'collab56121_role_admin': '403 Forbidden', 'collab56121_droit_valider': '403 Forbidden', 'collab56121_pas_votre_niveau': '403 Forbidden',
           'collab56121_auto_validation': '403 Forbidden', 'collab56121_deja_valide_par_vous': '403 Forbidden', 'collab56121_verrou_autre': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'collab56121_conflit': '409 Conflict', 'collab56121_demande_close': '409 Conflict',
           'collab56121_version_modifiee': '409 Conflict', 'collab56121_version_attendue': '409 Conflict', 'collab56121_cle_reutilisee': '409 Conflict',
           'collab56121_verrou_libre': '409 Conflict', 'collab56121_validation_requise': '409 Conflict', 'collab56121_validation_incomplete': '409 Conflict',
           'collab56121_destinataire_sans_acces': '409 Conflict', 'collab56121_requete_trop_longue': '413 Payload Too Large',
           'collab56121_controle_indisponible': '503 Service Unavailable', 'controle_acces_indisponible': '503 Service Unavailable'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS collab56121_reglages(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
  maj_par TEXT NOT NULL DEFAULT '', maj_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS collab56121_circuits(type_acte TEXT PRIMARY KEY, libelle TEXT NOT NULL, niveaux TEXT NOT NULL, actif INTEGER NOT NULL DEFAULT 1,
  revision INTEGER NOT NULL DEFAULT 1, maj_par TEXT NOT NULL DEFAULT '', maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS collab56121_demandes(id TEXT PRIMARY KEY, matter TEXT NOT NULL, type_acte TEXT NOT NULL, libelle_type TEXT NOT NULL,
  titre TEXT NOT NULL, nature TEXT NOT NULL, chemin TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL,
  taille INTEGER NOT NULL DEFAULT 0, niveaux TEXT NOT NULL, niveau INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL, demandeur TEXT NOT NULL,
  demandeur_nom TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS collab56121_demandes_matter ON collab56121_demandes(matter, etat);
CREATE INDEX IF NOT EXISTS collab56121_demandes_sha ON collab56121_demandes(sha256, etat);
CREATE TABLE IF NOT EXISTS collab56121_validations(id INTEGER PRIMARY KEY AUTOINCREMENT, demande TEXT NOT NULL, matter TEXT NOT NULL, niveau INTEGER NOT NULL,
  libelle TEXT NOT NULL, decision TEXT NOT NULL, compte TEXT NOT NULL, nom TEXT NOT NULL DEFAULT '', role TEXT NOT NULL, sha256 TEXT NOT NULL,
  motif TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS collab56121_validations_demande ON collab56121_validations(demande);
CREATE TABLE IF NOT EXISTS collab56121_fil(id TEXT PRIMARY KEY, matter TEXT NOT NULL, demande TEXT NOT NULL DEFAULT '', auteur TEXT NOT NULL,
  nom TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL, citation TEXT NOT NULL DEFAULT '', debut INTEGER NOT NULL DEFAULT -1, fin INTEGER NOT NULL DEFAULT -1,
  version TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL DEFAULT 'ouvert', resolu_par TEXT NOT NULL DEFAULT '', resolu_le TEXT NOT NULL DEFAULT '',
  cree_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS collab56121_fil_matter ON collab56121_fil(matter, cree_le);
CREATE TABLE IF NOT EXISTS collab56121_verrous(id TEXT PRIMARY KEY, chemin TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '', compte TEXT NOT NULL,
  nom TEXT NOT NULL DEFAULT '', moteur TEXT NOT NULL DEFAULT '', depuis TEXT NOT NULL, vu_le TEXT NOT NULL, participants TEXT NOT NULL DEFAULT '[]',
  etat TEXT NOT NULL, libere_par TEXT NOT NULL DEFAULT '', libere_le TEXT NOT NULL DEFAULT '');
CREATE UNIQUE INDEX IF NOT EXISTS collab56121_verrous_actif ON collab56121_verrous(chemin) WHERE etat='actif';
CREATE TABLE IF NOT EXISTS collab56121_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, le TEXT NOT NULL, compte TEXT NOT NULL, action TEXT NOT NULL,
  matter TEXT NOT NULL DEFAULT '', objet TEXT NOT NULL DEFAULT '', details TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS collab56121_journal_action ON collab56121_journal(action, le);
CREATE TABLE IF NOT EXISTS collab56121_sorties(id INTEGER PRIMARY KEY AUTOINCREMENT, le TEXT NOT NULL, canal TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '',
  sha256 TEXT NOT NULL, demande TEXT NOT NULL DEFAULT '', issue TEXT NOT NULL, compte TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS collab56121_ops(compte TEXT NOT NULL, cle TEXT NOT NULL, nature TEXT NOT NULL, empreinte TEXT NOT NULL, resultat TEXT NOT NULL,
  le TEXT NOT NULL, PRIMARY KEY(compte, cle));
'''
# Export de réversibilité (``export5688.MODULES_DECLARANTS``) : tout ce qui touche un dossier suit son dossier (dossiers réservés exclus).
EXPORT = (('dossiers', 'demandes_de_validation', 'collab56121_demandes', DESK, 'matter'),
          ('dossiers', 'validations_tracees', 'collab56121_validations', DESK, 'matter'),
          ('dossiers', 'fil_interne_du_dossier', 'collab56121_fil', DESK, 'matter'),
          ('dossiers', 'verrous_de_coedition', 'collab56121_verrous', DESK, 'matter'),
          ('dossiers', 'journal_de_la_collaboration', 'collab56121_journal', DESK, 'matter'),
          ('dossiers', 'controles_des_envois_au_client', 'collab56121_sorties', DESK, 'matter'),
          ('gouvernance', 'circuits_de_validation', 'collab56121_circuits', DESK, None),
          ('gouvernance', 'reglages_de_la_collaboration', 'collab56121_reglages', DESK, None))
EXPORT_EXCLUES = (('collab56121_ops', 'Reçus techniques d’idempotence des actions de collaboration (aucun contenu propre au cabinet).'),)
_PRETS = set()
_VERROU = threading.Lock()


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0], str(code or ''))


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(*parts):
    return hashlib.sha256('\x1f'.join(str(p) for p in parts).encode('utf-8')).hexdigest()


def ensure_schema(desk):
    """Migration additive (aucune table réécrite ni vidée) ; une fois par base (clé : identité du fichier, ensemble borné)."""
    # Clé = identité du fichier de la base (desk._schema_key), jamais la connexion : la garder ici empêchait sa libération (test_v56119_memoire)
    from .desk import _schema_key
    cle = _schema_key(desk.c) if isinstance(getattr(desk, 'c', None), dict) else None
    if cle is not None and cle in _PRETS:
        return
    with _VERROU:
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()
        if cle is None:
            return
        if len(_PRETS) > 256:
            _PRETS.clear()
        _PRETS.add(cle)


# ================================================================================================ textes et empreintes
def lignes(texte):
    """Lignes non vides, espaces réduits : la version exacte d'un texte ne dépend ni des fins de ligne ni des espaces en trop."""
    return [re.sub(r'\s+', ' ', l).strip() for l in str(texte or '').replace('\r\n', '\n').replace('\r', '\n').split('\n') if l.strip()]


def empreinte_lignes(ls):
    return hashlib.sha256('\n'.join(ls).encode('utf-8')).hexdigest()


def empreinte_texte(texte):
    return empreinte_lignes(lignes(texte))


def empreinte_octets(data):
    return hashlib.sha256(bytes(data)).hexdigest()


_CITATION_INTRO = re.compile(r'^(le |on |am |el ).{0,200}(a écrit|wrote|schrieb|escribió)\s*:?\s*$', re.I)


def corps_utile(texte):
    """Corps d'un courriel sans la partie citée d'une réponse (lignes « > », « Le … a écrit : ») ni ce qui suit le séparateur « -- »."""
    out = []
    for brut in str(texte or '').replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        l = brut.strip()
        if l in ('--', '-- ') or brut.rstrip('\n') == '-- ':
            break
        if l.startswith('>') or _CITATION_INTRO.match(l):
            break
        out.append(brut)
    return lignes('\n'.join(out))


# ================================================================================================ réglages
def _charger_json(valeur, defaut):
    try:
        v = json.loads(valeur)
        return v if isinstance(v, type(defaut)) else defaut
    except (TypeError, ValueError):
        return defaut


def _reglages_db(db):
    out = json.loads(json.dumps(DEFAUT))
    try:
        row = db.execute("SELECT valeur, revision FROM collab56121_reglages WHERE cle='reglages'").fetchone()
    except sqlite3.OperationalError:
        row = None
    if row:
        v = _charger_json(row[0], {})
        for k in ('perimetre_courriel', 'verrou_exclusif', 'associes'):
            if k in v:
                out[k] = v[k]
        out['canaux'].update({k: bool(x) for k, x in (v.get('canaux') or {}).items() if k in out['canaux']})
        out['seuils'].update({k: int(x) for k, x in (v.get('seuils') or {}).items() if k in out['seuils'] and isinstance(x, int)})
        out['revision'] = int(row[1])
    else:
        out['revision'] = 0
    return out


def reglages(desk):
    ensure_schema(desk)
    return _reglages_db(desk.db)


def _caches_db(db):
    try:
        row = db.execute("SELECT valeur FROM collab56121_reglages WHERE cle='caches'").fetchone()
    except sqlite3.OperationalError:
        row = None
    return _charger_json(row[0], {}) if row else {}


def rafraichir_caches(desk):
    """Adresses des clients (correspondants « client » du registre des dossiers) et signatures connues du cabinet, recopiées pour le contrôle
    des dépôts IMAP (``controle_depot`` n'a que la configuration de messagerie). Appelé aux écritures de ce module ; sans validation, rien."""
    from .common import load_matters
    clients = set()
    try:
        for m in load_matters(desk.c, unfiltered=True):
            for c in m.get('correspondents') or ():
                if c.get('role') == 'client' and '@' in str(c.get('email') or ''):
                    clients.add(str(c['email']).strip().lower())
    except Exception:   # noqa: BLE001 — registre illisible : les adresses des parties restent lues à chaque contrôle
        pass
    signatures = []
    try:
        from .signature56102 import effective
        t = str(effective(desk, 'cabinet').get('texte') or '').strip()
        if t:
            signatures.append(t)
    except Exception:   # noqa: BLE001
        pass
    desk.db.execute("INSERT INTO collab56121_reglages(cle,valeur,revision,maj_le) VALUES('caches',?,0,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur, "
                    "maj_le=excluded.maj_le", (json.dumps({'clients': sorted(clients)[:5000], 'signatures': signatures[:5]}), _now()))


def _admin(role):
    if role != 'administrateur':
        raise Stop('collab56121_role_admin')


def _revision(attendue, actuelle):
    try:
        if int(attendue) != int(actuelle):
            raise Stop('collab56121_conflit')
    except (TypeError, ValueError):
        raise Stop('collab56121_conflit') from None


def enregistrer_reglages(desk, acteur, data, auth=None):
    """Administrateur : canaux contrôlés, périmètre des courriels, verrou exclusif, associés désignés, seuils de surcharge (révision attendue)."""
    compte, role = acteur
    _admin(role)
    ensure_schema(desk)
    actuel = reglages(desk)
    _revision(data.get('revision'), actuel['revision'])
    v = {'canaux': {k: data.get('canal_' + k) is True for k, _ in CANAUX}, 'verrou_exclusif': data.get('verrou_exclusif') is True}
    perimetre = str(data.get('perimetre_courriel') or 'clients')
    if perimetre not in dict(PERIMETRES):
        raise Stop('collab56121_reglage_invalide')
    v['perimetre_courriel'] = perimetre
    seuils = {}
    for k, _, defaut in SEUILS:
        brut = data.get('seuil_' + k, defaut)
        try:
            n = int(str(brut).strip())
        except (TypeError, ValueError):
            raise Stop('collab56121_seuil_invalide') from None
        if not 1 <= n <= 500:
            raise Stop('collab56121_seuil_invalide')
        seuils[k] = n
    v['seuils'] = seuils
    connus = _membres(desk, auth)
    associes = []
    for brut in data.get('associes') or []:
        a = str(brut or '').strip()
        if a and a not in connus:
            raise Stop('collab56121_compte_inconnu')
        if a and a not in associes:
            associes.append(a)
    for k, x in data.items():   # cases « associe:<compte> » du formulaire
        if str(k).startswith('associe:') and x is True:
            a = str(k)[len('associe:'):]
            if a not in connus:
                raise Stop('collab56121_compte_inconnu')
            if a not in associes:
                associes.append(a)
    v['associes'] = associes[:20]
    n = desk.db.execute("INSERT INTO collab56121_reglages(cle,valeur,revision,maj_par,maj_le) VALUES('reglages',?,1,?,?) ON CONFLICT(cle) DO UPDATE SET "
                        "valeur=excluded.valeur, revision=collab56121_reglages.revision+1, maj_par=excluded.maj_par, maj_le=excluded.maj_le "
                        "WHERE collab56121_reglages.revision=?", (json.dumps(v, ensure_ascii=False), compte, _now(), actuel['revision'])).rowcount
    if n != 1:
        desk.db.rollback()
        raise Stop('collab56121_conflit')
    _journal(desk, compte, 'reglages', '', '', {k: v[k] for k in ('canaux', 'perimetre_courriel', 'verrou_exclusif', 'seuils')})
    rafraichir_caches(desk)
    desk.db.commit()
    return {'reglages': reglages(desk), 'message': 'Réglages de la collaboration enregistrés.'}


# ================================================================================================ circuits
def circuits(desk, actifs_seulement=False):
    ensure_schema(desk)
    sql = 'SELECT * FROM collab56121_circuits' + (' WHERE actif=1' if actifs_seulement else '') + ' ORDER BY libelle'
    out = []
    for r in desk.db.execute(sql):
        d = dict(r)
        d['niveaux'] = _charger_json(r['niveaux'], [])
        out.append(d)
    return out


def controle_actif(desk):
    ensure_schema(desk)
    return desk.db.execute('SELECT 1 FROM collab56121_circuits WHERE actif=1 LIMIT 1').fetchone() is not None


def _texte_ligne(valeur, maxi, code):
    t = re.sub(r'\s+', ' ', str(valeur or '')).strip()
    if not t or len(t) > maxi or any(ord(c) < 32 for c in t):
        raise Stop(code)
    return t


def libelle_qui(qui, connus=None):
    if qui.startswith('compte:'):
        m = (connus or {}).get(qui[len('compte:'):]) or {}
        return str(m.get('name') or qui[len('compte:'):])
    return dict(QUI).get(qui, qui)


def enregistrer_circuit(desk, acteur, data, auth=None):
    """Administrateur : crée ou modifie le circuit d'un type d'acte. ``niveaux`` : liste de ``{'libelle', 'qui'}`` (``associe``, ``avocat`` ou
    ``compte:<identifiant>``), 1 à 4 niveaux ; ``actif`` faux : le circuit est suspendu (jamais supprimé)."""
    compte, role = acteur
    _admin(role)
    ensure_schema(desk)
    type_acte = str(data.get('type_acte') or '').strip()
    if not TYPE.fullmatch(type_acte):
        raise Stop('collab56121_type_invalide')
    libelle = _texte_ligne(data.get('libelle') or dict(TYPES_SUGGERES).get(type_acte), 80, 'collab56121_circuit_invalide')
    connus = _membres(desk, auth)
    brut = data.get('niveaux')
    if brut is None:   # formulaire : niveau_1_qui, niveau_1_libelle…
        brut = [{'qui': data.get('niveau_%d_qui' % i), 'libelle': data.get('niveau_%d_libelle' % i)} for i in range(1, MAX_NIVEAUX + 1)
                if str(data.get('niveau_%d_qui' % i) or '').strip()]
    if not isinstance(brut, list) or not 1 <= len(brut) <= MAX_NIVEAUX:
        raise Stop('collab56121_circuit_invalide')
    niveaux = []
    for n in brut:
        if not isinstance(n, dict):
            raise Stop('collab56121_circuit_invalide')
        qui = str(n.get('qui') or '').strip()
        if qui.startswith('compte:'):
            if qui[len('compte:'):] not in connus:
                raise Stop('collab56121_compte_inconnu')
        elif qui not in dict(QUI):
            raise Stop('collab56121_circuit_invalide')
        lib = re.sub(r'\s+', ' ', str(n.get('libelle') or '')).strip()[:60] or libelle_qui(qui, connus)
        niveaux.append({'qui': qui, 'libelle': lib})
    actif = data.get('actif') is not False
    row = desk.db.execute('SELECT revision FROM collab56121_circuits WHERE type_acte=?', (type_acte,)).fetchone()
    maintenant = _now()
    if row is None:
        desk.db.execute('INSERT INTO collab56121_circuits(type_acte,libelle,niveaux,actif,revision,maj_par,maj_le) VALUES(?,?,?,?,1,?,?)',
                        (type_acte, libelle, json.dumps(niveaux, ensure_ascii=False), int(actif), compte, maintenant))
    else:
        if data.get('revision') not in (None, ''):
            _revision(data.get('revision'), row[0])
        desk.db.execute('UPDATE collab56121_circuits SET libelle=?, niveaux=?, actif=?, revision=revision+1, maj_par=?, maj_le=? WHERE type_acte=?',
                        (libelle, json.dumps(niveaux, ensure_ascii=False), int(actif), compte, maintenant, type_acte))
    _journal(desk, compte, 'circuit', '', type_acte, {'libelle': libelle, 'niveaux': niveaux, 'actif': actif})
    rafraichir_caches(desk)
    desk.db.commit()
    return {'type_acte': type_acte, 'message': 'Circuit « %s » enregistré : %s.' % (libelle, ' → '.join(n['libelle'] for n in niveaux))}


# ================================================================================================ membres, accès
def _membres(desk, auth=None):
    from .membres5650 import directory
    try:
        connus = directory(desk, auth)
    except Exception:   # noqa: BLE001
        connus = {}
    try:
        from .membres5650 import load
        confreres = set(load(desk.c['state_dir']).get('confreres') or ())
    except Exception:   # noqa: BLE001 — registre illisible : aucun confrère retiré, les contrôles d'accès refusent ensuite
        confreres = set()
    return {k: v for k, v in connus.items() if k not in confreres}


def _nom(desk, compte, auth=None, connus=None):
    m = (connus if connus is not None else _membres(desk, auth)).get(compte) or {}
    return str(m.get('name') or compte)


def _role_de(desk, compte, connus=None):
    if compte == 'cabinet':
        return 'administrateur'
    return str(((connus if connus is not None else _membres(desk)).get(compte) or {}).get('role') or '')


def _peut_lire(desk, acteur, mid):
    from . import acces5697
    try:
        return acces5697.peut_lire_dossier(desk, acteur, mid)
    except Stop as ex:
        if str(ex) in ('controle_acces_indisponible',):
            raise
        return False


def _perimetre(desk, acteur):
    """Périmètre de l'acteur calculé une fois pour une liste (registre des accès illisible : tout est refusé, jamais « aucune restriction »)."""
    from . import acces5697
    try:
        return acces5697.dossiers_autorises(desk, acteur)
    except Stop:
        class _Rien:
            def __contains__(self, _x):
                return False
        return _Rien()


def dossier(desk, acteur, mid):
    """Dossier existant ET visible de l'acteur (même refus neutre sinon)."""
    from .common import load_matters
    mid = str(mid or '').strip()
    if not mid or len(mid) > 200:
        raise Stop('collab56121_introuvable')
    m = next((x for x in load_matters(desk.c, unfiltered=True) if str(x.get('id')) == mid), None)
    if m is None or not _peut_lire(desk, acteur, mid):
        raise Stop('collab56121_introuvable')
    return m


def _associes(desk):
    return set(reglages(desk).get('associes') or ())


def est_associe(desk, acteur):
    compte, role = acteur
    return role == 'administrateur' or compte in _associes(desk)


def _droit(desk, acteur, droit):
    from .membres5650 import effective_rights, is_confrere
    compte, role = acteur
    if role == 'administrateur':
        return True
    try:
        if is_confrere(desk.c['state_dir'], compte):
            return False
        return bool(effective_rights(desk.c['state_dir'], compte, role).get(droit))
    except Stop:
        return False


def _journal(desk, compte, action, matter, objet, details=None):
    desk.db.execute('INSERT INTO collab56121_journal(le,compte,action,matter,objet,details) VALUES(?,?,?,?,?,?)',
                    (_now(), str(compte)[:120], action, str(matter or ''), str(objet or '')[:300], json.dumps(details or {}, ensure_ascii=False)[:4000]))


def _executer(desk, compte, cle, nature, parametres, fn):
    """Idempotence : même clé et même demande → même résultat (rejoué) ; même clé, autre demande → refus."""
    if not CLE.fullmatch(str(cle or '')):
        raise Stop('collab56121_cle_requise')
    empreinte = _sha(nature, json.dumps(parametres, sort_keys=True, ensure_ascii=False, default=str))
    row = desk.db.execute('SELECT * FROM collab56121_ops WHERE compte=? AND cle=?', (compte, cle)).fetchone()
    if row:
        if row['empreinte'] != empreinte:
            raise Stop('collab56121_cle_reutilisee')
        return {**json.loads(row['resultat']), 'rejoue': True}
    out = fn()
    desk.db.execute('INSERT INTO collab56121_ops(compte,cle,nature,empreinte,resultat,le) VALUES(?,?,?,?,?,?)',
                    (compte, cle, nature, empreinte, json.dumps(out, ensure_ascii=False, default=str), _now()))
    desk.db.commit()
    return {**out, 'rejoue': False}


# ================================================================================================ verrous de coédition
def _verrou_vue(r, maintenant=None):
    d = dict(r)
    d['participants'] = _charger_json(r['participants'], [])
    try:
        age = (datetime.fromisoformat(maintenant or _now()) - datetime.fromisoformat(r['vu_le'])).total_seconds() / 3600
    except (TypeError, ValueError):
        age = 0
    d['abandon'] = r['etat'] == 'actif' and age >= ABANDON_HEURES
    d['nom_document'] = PurePosixPath(r['chemin']).name
    return d


def poser_verrou(desk, chemin, matter, compte, nom, role='avocat', moteur='onlyoffice'):
    """Ouverture en modification : pose le verrou (ou rejoint la coédition). Rend ``{'verrou', 'lecture_seule', 'message'}`` ;
    ``lecture_seule`` vrai seulement si le cabinet a choisi le verrou exclusif et qu'une autre personne tient le verrou."""
    ensure_schema(desk)
    maintenant = _now()
    compte = str(compte or 'cabinet')
    row = desk.db.execute("SELECT * FROM collab56121_verrous WHERE chemin=? AND etat='actif'", (chemin,)).fetchone()
    if row is None:
        vid = secrets.token_hex(10)
        try:
            desk.db.execute("INSERT INTO collab56121_verrous(id,chemin,matter,compte,nom,moteur,depuis,vu_le,participants,etat) VALUES(?,?,?,?,?,?,?,?,?,'actif')",
                            (vid, chemin, str(matter or ''), compte, str(nom or compte)[:120], moteur, maintenant, maintenant, json.dumps([])))
            _journal(desk, compte, 'verrou_pose', matter, chemin, {'moteur': moteur})
            desk.db.commit()
        except sqlite3.IntegrityError:   # posé au même instant par une autre requête : on relit
            desk.db.rollback()
        row = desk.db.execute("SELECT * FROM collab56121_verrous WHERE chemin=? AND etat='actif'", (chemin,)).fetchone()
    if row is None:
        return {'verrou': None, 'lecture_seule': False, 'message': ''}
    if row['compte'] == compte:
        desk.db.execute('UPDATE collab56121_verrous SET vu_le=? WHERE id=?', (maintenant, row['id']))
        desk.db.commit()
        v = _verrou_vue(desk.db.execute('SELECT * FROM collab56121_verrous WHERE id=?', (row['id'],)).fetchone())
        return {'verrou': v, 'lecture_seule': False, 'message': 'Vous modifiez ce document depuis %s.' % heure_lisible(desk, v['depuis'])}
    exclusif = reglages(desk)['verrou_exclusif']
    if exclusif:
        v = _verrou_vue(row)
        return {'verrou': v, 'lecture_seule': True,
                'message': 'En cours de modification par %s depuis %s : ouvert en lecture seule. Demandez-lui de libérer le document, ou à '
                           'l’administrateur.' % (v['nom'], heure_lisible(desk, v['depuis']))}
    participants = _charger_json(row['participants'], [])
    if compte not in [p.get('compte') for p in participants]:
        participants.append({'compte': compte, 'nom': str(nom or compte)[:120], 'depuis': maintenant})
        desk.db.execute('UPDATE collab56121_verrous SET participants=?, vu_le=? WHERE id=?', (json.dumps(participants[-10:], ensure_ascii=False), maintenant, row['id']))
        _journal(desk, compte, 'coedition_rejointe', row['matter'], chemin, {'titulaire': row['compte']})
        desk.db.commit()
    v = _verrou_vue(desk.db.execute('SELECT * FROM collab56121_verrous WHERE id=?', (row['id'],)).fetchone())
    return {'verrou': v, 'lecture_seule': False,
            'message': 'Coédition : %s modifie aussi ce document depuis %s.' % (v['nom'], heure_lisible(desk, v['depuis']))}


def fermer_document(desk, chemin):
    """Rappel « document fermé » du serveur de documents (statut 2 ou 4) : le verrou actif est clos, sans rien supprimer."""
    ensure_schema(desk)
    row = desk.db.execute("SELECT * FROM collab56121_verrous WHERE chemin=? AND etat='actif'", (chemin,)).fetchone()
    if row is None:
        return False
    desk.db.execute("UPDATE collab56121_verrous SET etat='ferme', libere_par='serveur_de_documents', libere_le=? WHERE id=? AND etat='actif'", (_now(), row['id']))
    _journal(desk, 'serveur_de_documents', 'verrou_ferme', row['matter'], chemin, {})
    desk.db.commit()
    return True


def liberer_verrou(desk, acteur, data):
    """Libération par l'auteur du verrou ou l'administrateur (dossier relu : un verrou d'un dossier invisible est « introuvable »)."""
    compte, role = acteur
    ensure_schema(desk)
    vid = str(data.get('verrou') or '')
    row = desk.db.execute('SELECT * FROM collab56121_verrous WHERE id=?', (vid,)).fetchone()
    if row is None or (row['matter'] and not _peut_lire(desk, acteur, row['matter'])):
        raise Stop('collab56121_introuvable')
    if row['etat'] != 'actif':
        raise Stop('collab56121_verrou_libre')
    if row['compte'] != compte and role != 'administrateur':
        raise Stop('collab56121_verrou_autre')
    n = desk.db.execute("UPDATE collab56121_verrous SET etat='libere', libere_par=?, libere_le=? WHERE id=? AND etat='actif'", (compte, _now(), vid)).rowcount
    if n != 1:
        raise Stop('collab56121_verrou_libre')
    _journal(desk, compte, 'verrou_libere', row['matter'], row['chemin'], {'titulaire': row['compte'], 'par_administrateur': row['compte'] != compte})
    desk.db.commit()
    desk.audit('collab56121_verrou_libere', {'matter': row['matter'], 'par': compte})
    return {'message': 'Verrou libéré : « %s » peut de nouveau être modifié par tous.' % PurePosixPath(row['chemin']).name}


def verrous(desk, acteur, matter=None, actifs=True):
    ensure_schema(desk)
    sql, args = 'SELECT * FROM collab56121_verrous WHERE 1=1', []
    if actifs:
        sql += " AND etat='actif'"
    if matter is not None:
        sql += ' AND matter=?'
        args.append(str(matter))
    maintenant = _now()
    per = _perimetre(desk, acteur)
    return [_verrou_vue(r, maintenant) for r in desk.db.execute(sql + ' ORDER BY depuis DESC LIMIT 200', args) if r['matter'] in per]


def heure_lisible(desk, iso):
    try:
        from .partage_client56109 import tz
        dt = datetime.fromisoformat(str(iso)).astimezone(tz(desk))
    except Exception:   # noqa: BLE001
        try:
            dt = datetime.fromisoformat(str(iso))
        except (TypeError, ValueError):
            return str(iso or '')
    return dt.strftime('%d/%m/%Y à %H:%M')


# ================================================================================================ demandes de validation
def _lire_document(desk, m, chemin):
    """Octets d'un document du dossier, chemin relu côté serveur (racines, appartenance au dossier) ; jamais d'après le navigateur seul."""
    from . import office440
    from .common import clean_path, under
    try:
        chemin = clean_path(chemin)
    except Stop:
        raise Stop('collab56121_document_invalide') from None
    if not m.get('path') or not under(chemin, m['path']):
        raise Stop('collab56121_document_invalide')
    try:
        from .web440 import allowed_path
        chemin = allowed_path(desk, chemin)
        client = office440.dav_client(desk)
        info = client.stat(chemin)
        data = client.download(info)
    except Stop as ex:
        if str(ex).startswith(('collab56121_', 'dossier_hors_racines')):
            raise Stop('collab56121_document_invalide') from None
        raise Stop('collab56121_document_illisible') from None
    if not isinstance(data, (bytes, bytearray)):
        raise Stop('collab56121_document_illisible')
    return chemin, bytes(data)


def _texte_document(chemin, data):
    ext = PurePosixPath(chemin).suffix.lower()
    if ext not in EXTENSIONS_TEXTE:
        return ''
    try:
        from .documents5697 import texte_de
        return str(texte_de(data, ext) or '')[:MAX_TEXTE]
    except Exception:   # noqa: BLE001 — texte non extractible : les commentaires citent le passage sans position
        return ''


def _demande(desk, acteur, did):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM collab56121_demandes WHERE id=?', (str(did or ''),)).fetchone()
    if row is None or not _peut_lire(desk, acteur, row['matter']):
        raise Stop('collab56121_introuvable')
    return row


def demander(desk, acteur, data, auth=None):
    """Demande de validation d'une version exacte (trois rôles, accès au dossier relu). Une demande ouverte pour la même version du même
    dossier est rendue telle quelle (pas de doublon)."""
    compte, role = acteur
    ensure_schema(desk)
    m = dossier(desk, acteur, data.get('dossier'))
    type_acte = str(data.get('type_acte') or '')
    circuit = desk.db.execute('SELECT * FROM collab56121_circuits WHERE type_acte=? AND actif=1', (type_acte,)).fetchone()
    if circuit is None:
        raise Stop('collab56121_circuit_absent')
    titre = _texte_ligne(data.get('titre'), 200, 'collab56121_titre_invalide')
    nature = 'texte' if data.get('nature') == 'texte' else 'document'
    if nature == 'document':
        chemin, octets = _lire_document(desk, m, data.get('chemin'))
        sha, taille, texte = empreinte_octets(octets), len(octets), _texte_document(chemin, octets)
    else:
        texte = str(data.get('texte') or '').replace('\r\n', '\n')
        if not texte.strip() or len(texte) > MAX_TEXTE:
            raise Stop('collab56121_texte_invalide')
        chemin, sha, taille = '', empreinte_texte(texte), len(texte.encode('utf-8'))
    parametres = {'d': m['id'], 't': type_acte, 'n': nature, 's': sha, 'ti': titre}

    def faire():
        deja = desk.db.execute("SELECT id FROM collab56121_demandes WHERE matter=? AND sha256=? AND etat='en_cours'", (m['id'], sha)).fetchone()
        if deja:
            return {'id': deja[0], 'existante': True}
        did = secrets.token_hex(10)
        maintenant = _now()
        desk.db.execute('INSERT INTO collab56121_demandes(id,matter,type_acte,libelle_type,titre,nature,chemin,texte,sha256,taille,niveaux,niveau,etat,'
                        'demandeur,demandeur_nom,cree_le,maj_le,revision) VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,?,?,?,1)',
                        (did, m['id'], type_acte, circuit['libelle'], titre, nature, chemin, texte, sha, taille, circuit['niveaux'], 'en_cours', compte,
                         _nom(desk, compte, auth), maintenant, maintenant))
        _journal(desk, compte, 'demande', m['id'], did, {'type_acte': type_acte, 'nature': nature, 'sha256': sha})
        rafraichir_caches(desk)
        return {'id': did, 'existante': False}

    out = _executer(desk, compte, data.get('cle'), 'demander', parametres, faire)
    desk.audit('collab56121_demande', {'matter': m['id'], 'type_acte': type_acte, 'par': compte})
    msg = 'Une demande est déjà en attente pour cette version.' if out.get('existante') else \
        'Demande de validation envoyée au circuit « %s ». Rien ne part au client avant le dernier niveau.' % circuit['libelle']
    return {'id': out['id'], 'sha256': sha, 'message': msg}


def _peut_valider_niveau(desk, acteur, niveau):
    compte, role = acteur
    qui = niveau.get('qui', '')
    if qui.startswith('compte:'):
        return compte == qui[len('compte:'):]
    if qui == 'associe':
        return est_associe(desk, acteur)
    if qui == 'avocat':
        return role in ('avocat', 'administrateur') or compte in _associes(desk)
    return False


def peut_valider(desk, acteur, row):
    """Vrai si l'acteur peut décider le niveau courant (sans lever) : l'interface n'affiche les boutons qu'à lui."""
    try:
        _controle_decision(desk, acteur, row)
        return True
    except Stop:
        return False


def _controle_decision(desk, acteur, row):
    compte, _role = acteur
    if row['etat'] != 'en_cours':
        raise Stop('collab56121_demande_close')
    niveaux = _charger_json(row['niveaux'], [])
    if not 0 <= row['niveau'] < len(niveaux):
        raise Stop('collab56121_demande_close')
    if not _droit(desk, acteur, 'valider'):
        raise Stop('collab56121_droit_valider')
    if row['demandeur'] == compte:
        raise Stop('collab56121_auto_validation')
    if not _peut_valider_niveau(desk, acteur, niveaux[row['niveau']]):
        raise Stop('collab56121_pas_votre_niveau')
    if desk.db.execute("SELECT 1 FROM collab56121_validations WHERE demande=? AND compte=? AND decision='valide'", (row['id'], compte)).fetchone():
        raise Stop('collab56121_deja_valide_par_vous')
    return niveaux


def decider(desk, acteur, data, auth=None):
    """Valider ou refuser le niveau courant. La version décidée doit être la version exacte de la demande (empreinte envoyée par la page) ; un
    document du stockage est relu : s'il a changé depuis la demande, rien n'est validé."""
    compte, role = acteur
    row = _demande(desk, acteur, data.get('demande'))
    _revision(data.get('revision'), row['revision'])
    niveaux = _controle_decision(desk, acteur, row)
    if str(data.get('sha256') or '') != row['sha256']:
        raise Stop('collab56121_version_attendue')
    decision = 'refuse' if data.get('decision') == 'refuser' else 'valide'
    motif = re.sub(r'\s+', ' ', str(data.get('motif') or '')).strip()[:1000]
    if decision == 'refuse' and len(motif) < 5:
        raise Stop('collab56121_motif_requis')
    if row['nature'] == 'document' and decision == 'valide':
        m = dossier(desk, acteur, row['matter'])
        _chemin, octets = _lire_document(desk, m, row['chemin'])
        if empreinte_octets(octets) != row['sha256']:
            raise Stop('collab56121_version_modifiee')
    niveau = niveaux[row['niveau']]
    dernier = row['niveau'] + 1 >= len(niveaux)
    etat = 'refusee' if decision == 'refuse' else ('validee' if dernier else 'en_cours')
    prochain = row['niveau'] if decision == 'refuse' else row['niveau'] + 1
    maintenant = _now()
    n = desk.db.execute('UPDATE collab56121_demandes SET etat=?, niveau=?, maj_le=?, revision=revision+1 WHERE id=? AND revision=? AND etat=?',
                        (etat, prochain, maintenant, row['id'], row['revision'], 'en_cours')).rowcount
    if n != 1:
        desk.db.rollback()
        raise Stop('collab56121_conflit')
    desk.db.execute('INSERT INTO collab56121_validations(demande,matter,niveau,libelle,decision,compte,nom,role,sha256,motif,le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (row['id'], row['matter'], row['niveau'], niveau['libelle'], decision, compte, _nom(desk, compte, auth), role, row['sha256'], motif,
                     maintenant))
    _journal(desk, compte, 'validation' if decision == 'valide' else 'refus', row['matter'], row['id'],
             {'niveau': row['niveau'], 'libelle': niveau['libelle'], 'sha256': row['sha256']})
    desk.db.commit()
    desk.audit('collab56121_' + decision, {'matter': row['matter'], 'demande': row['id'], 'niveau': row['niveau'], 'par': compte})
    if decision == 'refuse':
        msg = 'Refus enregistré (niveau « %s ») ; la personne qui a demandé la validation le voit dans le fil.' % niveau['libelle']
    elif dernier:
        msg = 'Validation complète : cette version exacte peut partir au client.'
    else:
        msg = 'Niveau « %s » validé ; la demande passe au niveau « %s ».' % (niveau['libelle'], niveaux[prochain]['libelle'])
    return {'etat': etat, 'message': msg}


def retirer(desk, acteur, data):
    """Le demandeur (ou l'administrateur) retire une demande en attente ; rien n'est supprimé."""
    compte, role = acteur
    row = _demande(desk, acteur, data.get('demande'))
    _revision(data.get('revision'), row['revision'])
    if row['etat'] != 'en_cours':
        raise Stop('collab56121_demande_close')
    if row['demandeur'] != compte and role != 'administrateur':
        raise Stop('collab56121_role')
    desk.db.execute("UPDATE collab56121_demandes SET etat='retiree', maj_le=?, revision=revision+1 WHERE id=? AND revision=?", (_now(), row['id'], row['revision']))
    _journal(desk, compte, 'retrait', row['matter'], row['id'], {})
    desk.db.commit()
    return {'message': 'Demande retirée.'}


def demandes(desk, acteur, matter=None, etats=None, limite=100):
    ensure_schema(desk)
    sql, args = 'SELECT * FROM collab56121_demandes WHERE 1=1', []
    if matter is not None:
        sql += ' AND matter=?'
        args.append(str(matter))
    if etats:
        sql += ' AND etat IN (%s)' % ','.join('?' * len(etats))
        args.extend(etats)
    out = []
    per = _perimetre(desk, acteur)
    for r in desk.db.execute(sql + " ORDER BY CASE etat WHEN 'en_cours' THEN 0 ELSE 1 END, maj_le DESC LIMIT ?", args + [int(limite)]):
        if not r['matter'] or r['matter'] not in per:
            continue
        d = dict(r)
        d['niveaux'] = _charger_json(r['niveaux'], [])
        d['validations'] = [dict(v) for v in desk.db.execute('SELECT * FROM collab56121_validations WHERE demande=? ORDER BY id', (r['id'],))]
        d['peut_decider'] = peut_valider(desk, acteur, r)
        d['niveau_libelle'] = d['niveaux'][r['niveau']]['libelle'] if r['etat'] == 'en_cours' and r['niveau'] < len(d['niveaux']) else ''
        out.append(d)
    return out


def a_valider(desk, acteur, limite=30):
    """Demandes dont l'acteur peut décider le niveau courant (file « À décider »)."""
    return [d for d in demandes(desk, acteur, etats=('en_cours',), limite=200) if d['peut_decider']][:limite]


# ================================================================================================ fil de discussion et commentaires
def ecrire(desk, acteur, data, auth=None):
    """Message dans le fil du dossier, rattaché ou non à une demande ; commentaire sur un passage : ``citation`` (et, pour un texte connu,
    ``debut`` / ``fin`` relus : la citation doit être exactement ce passage de la version de la demande)."""
    compte, role = acteur
    ensure_schema(desk)
    m = dossier(desk, acteur, data.get('dossier'))
    texte = str(data.get('texte') or '').strip()
    if not texte or len(texte) > MAX_MESSAGE:
        raise Stop('collab56121_message_invalide')
    did, citation, debut, fin, version = str(data.get('demande') or ''), '', -1, -1, ''
    if did:
        row = _demande(desk, acteur, did)
        if row['matter'] != m['id']:
            raise Stop('collab56121_introuvable')
        version = row['sha256']
        citation = str(data.get('citation') or '').strip()[:2000]
        if citation:
            try:
                debut, fin = int(data.get('debut', -1)), int(data.get('fin', -1))
            except (TypeError, ValueError):
                raise Stop('collab56121_passage_invalide') from None
            if row['texte']:
                if debut < 0 and fin < 0:                       # citation recopiée à la main : retrouvée dans la version, sinon refusée
                    debut = row['texte'].find(citation)
                    fin = debut + len(citation) if debut >= 0 else -1
                if not (0 <= debut < fin <= len(row['texte'])) or row['texte'][debut:fin].strip() != citation:
                    raise Stop('collab56121_passage_invalide')
            else:
                debut, fin = -1, -1
    parametres = {'d': m['id'], 'x': _sha(texte), 'q': did, 'c': _sha(citation), 'p': [debut, fin]}

    def faire():
        fid = secrets.token_hex(10)
        desk.db.execute('INSERT INTO collab56121_fil(id,matter,demande,auteur,nom,texte,citation,debut,fin,version,etat,cree_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                        (fid, m['id'], did, compte, _nom(desk, compte, auth), texte, citation, debut, fin, version, 'ouvert', _now()))
        _journal(desk, compte, 'commentaire' if citation else 'message', m['id'], fid, {'demande': did})
        return {'id': fid}

    out = _executer(desk, compte, data.get('cle'), 'ecrire', parametres, faire)
    return {'id': out['id'], 'message': 'Commentaire rattaché au passage.' if citation else 'Message ajouté au fil du dossier.'}


def resoudre(desk, acteur, data):
    compte, role = acteur
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM collab56121_fil WHERE id=?', (str(data.get('message') or ''),)).fetchone()
    if row is None or not _peut_lire(desk, acteur, row['matter']):
        raise Stop('collab56121_introuvable')
    if row['etat'] != 'ouvert':
        return {'message': 'Déjà résolu.'}
    demandeur = ''
    if row['demande']:
        d = desk.db.execute('SELECT demandeur FROM collab56121_demandes WHERE id=?', (row['demande'],)).fetchone()
        demandeur = d[0] if d else ''
    if compte not in (row['auteur'], demandeur) and role != 'administrateur':
        raise Stop('collab56121_role')
    desk.db.execute("UPDATE collab56121_fil SET etat='resolu', resolu_par=?, resolu_le=? WHERE id=?", (compte, _now(), row['id']))
    _journal(desk, compte, 'commentaire_resolu', row['matter'], row['id'], {})
    desk.db.commit()
    return {'message': 'Commentaire marqué comme traité.'}


def fil(desk, acteur, matter, limite=200):
    ensure_schema(desk)
    if not _peut_lire(desk, acteur, matter):
        raise Stop('collab56121_introuvable')
    return [dict(r) for r in desk.db.execute('SELECT * FROM collab56121_fil WHERE matter=? ORDER BY cree_le, id LIMIT ?', (str(matter), int(limite)))]


# ================================================================================================ contrôle commun des envois au client
def _validee(db, sha, matter=''):
    """(demande validée, demande en attente) pour cette empreinte (et ce dossier si donné)."""
    q = "SELECT id FROM collab56121_demandes WHERE sha256=? AND etat=?" + (' AND matter=?' if matter else '') + ' ORDER BY maj_le DESC LIMIT 1'
    a = (sha, 'validee') + ((matter,) if matter else ())
    b = (sha, 'en_cours') + ((matter,) if matter else ())
    ok = db.execute(q, a).fetchone()
    return (ok[0] if ok else ''), ('' if ok else ((db.execute(q, b).fetchone() or [''])[0]))


def _actif_db(db, canal):
    if not db.execute('SELECT 1 FROM collab56121_circuits WHERE actif=1 LIMIT 1').fetchone():
        return None
    reg = _reglages_db(db)
    return reg if reg['canaux'].get(canal) else None


def exiger_validation(desk, canal, matter, empreintes, compte='', objet=''):
    """Contrôle commun, appelé juste avant qu'un envoi au client ne parte. Sans circuit réglé (ou canal non contrôlé) : rien n'est exigé. Sinon
    chaque empreinte doit être celle d'une version validée jusqu'au dernier niveau (dans ce dossier) ; sinon ``Stop`` lisible et rien ne part.
    Chaque issue est inscrite (``collab56121_sorties``) sans valider la transaction de l'appelant."""
    ensure_schema(desk)
    try:
        reg = _actif_db(desk.db, canal)
    except sqlite3.Error:
        raise Stop('collab56121_controle_indisponible') from None
    if reg is None:
        return {'controle': False}
    vues = []
    for sha in [str(x or '') for x in empreintes if x]:
        ok, attente = _validee(desk.db, sha, str(matter or ''))
        issue = 'permis' if ok else 'refuse'
        libre = not desk.db.in_transaction                 # hors transaction de l'appelant : l'issue est écrite tout de suite (un refus reste tracé)
        desk.db.execute('INSERT INTO collab56121_sorties(le,canal,matter,sha256,demande,issue,compte) VALUES(?,?,?,?,?,?,?)',
                        (_now(), canal, str(matter or ''), sha, ok or attente, issue, str(compte or '')[:120]))
        if libre:
            desk.db.commit()
        if not ok:
            raise Stop('collab56121_validation_incomplete' if attente else 'collab56121_validation_requise')
        vues.append(ok)
    return {'controle': True, 'demandes': vues}


def _adresses(message, champs=('To', 'Cc', 'Bcc')):
    from email.utils import getaddresses
    valeurs = []
    for c in champs:
        valeurs.extend(str(v) for v in (message.get_all(c) or []))
    return {a.strip().lower() for _n, a in getaddresses(valeurs) if '@' in a}


def _corps_et_pieces(message):
    texte, pieces = '', []
    try:
        corps = message.get_body(preferencelist=('plain',)) if hasattr(message, 'get_body') else None
    except Exception:   # noqa: BLE001
        corps = None
    if corps is not None:
        try:
            texte = corps.get_content()
        except Exception:   # noqa: BLE001
            texte = ''
    for part in message.walk():
        if part.is_multipart():
            continue
        dispo = str(part.get('Content-Disposition') or '').lower()
        if part.get_filename() or dispo.startswith('attachment'):
            data = part.get_payload(decode=True) or b''
            pieces.append(empreinte_octets(data))
        elif corps is None and part.get_content_type() == 'text/plain' and not texte:
            try:
                texte = (part.get_payload(decode=True) or b'').decode(part.get_content_charset() or 'utf-8', 'replace')
            except LookupError:
                texte = ''
    return texte, pieces


def _clients_db(db):
    clients = set(_caches_db(db).get('clients') or ())
    for sql in ("SELECT courriel FROM dossier_parties5697 WHERE role='client' AND courriel LIKE '%@%'",
                "SELECT courriel FROM ec_personnes56120 WHERE courriel LIKE '%@%'"):
        try:
            clients |= {str(r[0]).strip().lower() for r in db.execute(sql)}
        except sqlite3.OperationalError:
            continue
    return clients


def _verifier_message(db, message, signature_cfg=''):
    """Cœur commun des dépôts : rend None (rien à contrôler ou tout est validé) ou lève ``Stop``."""
    reg = _actif_db(db, 'courriel')
    if reg is None:
        return None
    if reg['perimetre_courriel'] == 'clients' and not (_adresses(message) & _clients_db(db)):
        return None
    texte, pieces = _corps_et_pieces(message)
    for sha in pieces:
        ok, attente = _validee(db, sha)
        if not ok:
            raise Stop('collab56121_validation_incomplete' if attente else 'collab56121_validation_requise')
    ls = corps_utile(texte)
    if not ls:
        return None
    signatures = [lignes(s) for s in ([signature_cfg] + list(_caches_db(db).get('signatures') or ())) if str(s or '').strip()]
    candidats = [ls] + [ls[:-len(s)] for s in signatures if s and len(ls) > len(s) and ls[-len(s):] == s]
    attente = ''
    for c in candidats:
        ok, att = _validee(db, empreinte_lignes(c))
        if ok:
            return None
        attente = attente or att
    raise Stop('collab56121_validation_incomplete' if attente else 'collab56121_validation_requise')


def controle_message(desk, message, compte=''):
    """Dépôt d'un brouillon avec une base ouverte (Gmail, autres circuits) : même règle que ``controle_depot``."""
    ensure_schema(desk)
    try:
        _verifier_message(desk.db, message, str((desk.c.get('mail') or {}).get('signature') or ''))
    except sqlite3.Error:
        raise Stop('collab56121_controle_indisponible') from None


def controle_depot(mail_cfg, message):
    """Dépôt IMAP d'un brouillon (``mailbox.Mailbox.append_draft``, tous les circuits) : base relue en lecture seule, sans ``Desk``. Sans
    circuit réglé, sans table ou sans base : rien n'est exigé. Base illisible alors qu'un circuit existe : refus prudent."""
    state = str((mail_cfg or {}).get('etat5689') or (mail_cfg or {}).get('_state_dir') or '')
    if not state:
        return
    path = Path(state) / DESK
    if not path.is_file():
        return
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
    except sqlite3.Error:
        return
    try:
        try:
            db.execute('SELECT 1 FROM collab56121_circuits LIMIT 1')
        except sqlite3.OperationalError as ex:
            if 'no such table' in str(ex):
                return
            raise Stop('collab56121_controle_indisponible') from None
        try:
            _verifier_message(db, message, str((mail_cfg or {}).get('signature') or ''))
        except sqlite3.Error:
            raise Stop('collab56121_controle_indisponible') from None
    finally:
        db.close()


# ================================================================================================ charge de travail
def _semaine(aujourdhui):
    lundi = aujourdhui - timedelta(days=aujourdhui.weekday())
    return lundi, lundi + timedelta(days=6)


def _aujourdhui(desk):
    try:
        from .facturation5653 import _today
        return _today(desk)
    except Exception:   # noqa: BLE001
        return date.today()


def responsables(desk, mids):
    """Responsable de chaque dossier, lu à la source de vérité existante (``portefeuille5697`` : registre unique des affaires s'il a la ligne,
    sinon le portefeuille) ; aucun second registre."""
    from . import portefeuille5697 as PF
    PF.schema(desk)
    out = {}
    for mid in mids:
        r = PF._responsable(desk, PF._ligne(desk, mid))   # noqa: SLF001 — lecture du même responsable que la fiche du dossier
        if r:
            out[mid] = r
    return out


def charge(desk, acteur, auth=None):
    """Par personne : dossiers suivis, tâches ouvertes (dont en retard et à 7 jours), échéances inscrites à 7 et 14 jours (dossiers dont elle
    est responsable), temps validé de la semaine (visible selon le droit « facturation » / « voir les honoraires »), alertes de surcharge.
    Seuls comptent les dossiers que l'acteur peut voir."""
    from .common import load_matters, matter_display
    from . import time500
    ensure_schema(desk)
    connus = _membres(desk, auth)
    reg = reglages(desk)
    per = _perimetre(desk, acteur)
    visibles = {str(m['id']): m for m in load_matters(desk.c, unfiltered=True) if m.get('id') and str(m['id']) in per}
    resp = responsables(desk, set(visibles))
    jour = _aujourdhui(desk)
    lundi, dimanche = _semaine(jour)
    gens = {}

    def p(compte):
        if compte not in gens:
            m = connus.get(compte) or {}
            gens[compte] = {'compte': compte, 'nom': str(m.get('name') or compte or 'Sans responsable'), 'role': m.get('role') or '',
                            'dossiers': [], 'taches': 0, 'taches_retard': 0, 'taches_7j': 0, 'echeances_7j': 0, 'echeances_14j': 0,
                            'minutes': None, 'alertes': [], 'inconnu': compte not in connus}
        return gens[compte]
    for c in connus:
        p(c)
    for mid, m in visibles.items():
        r = resp.get(mid, '')
        if r:
            p(r)['dossiers'].append({'id': mid, 'nom': matter_display(m)})
    try:
        from . import taches5688
        taches = taches5688.open_tasks(desk)
    except Exception:   # noqa: BLE001 — registre des tâches illisible : la charge reste lisible sans lui
        taches = []
    for t in taches:
        if t.get('matter') and str(t['matter']) not in visibles:
            continue
        if t.get('statut') not in ('a_faire', 'en_cours', 'bloquee'):
            continue
        r = t.get('responsable') or ''
        if not r:
            continue
        x = p(r)
        x['taches'] += 1
        due = str(t.get('due') or '')[:10]
        if due:
            if due < jour.isoformat():
                x['taches_retard'] += 1
            elif due <= (jour + timedelta(days=7)).isoformat():
                x['taches_7j'] += 1
    try:
        rows = desk.db.execute("SELECT matter, due FROM deadlines450 WHERE status IN ('confirmee','manuel') AND due>=? AND due<=?",
                               (jour.isoformat(), (jour + timedelta(days=14)).isoformat())).fetchall()
    except sqlite3.OperationalError:
        rows = []
    for r in rows:
        if r[0] not in visibles or not resp.get(r[0]):
            continue
        x = p(resp[r[0]])
        x['echeances_14j'] += 1
        if r[1] <= (jour + timedelta(days=7)).isoformat():
            x['echeances_7j'] += 1
    temps_tous = time500.sees_all(desk, acteur[0], acteur[1])
    try:
        entrees = time500.entries(desk, since=lundi.isoformat(), until=dimanche.isoformat(), viewer=acteur)
    except Stop:
        entrees = []
    for t in time500.by_person(entrees):
        if t['author'] and (temps_tous or t['author'] == acteur[0]):
            p(t['author'])['minutes'] = t['minutes']
    for x in gens.values():
        if temps_tous or x['compte'] == acteur[0]:
            x['minutes'] = x['minutes'] or 0
        s = reg['seuils']
        for cle, valeur, lib in (('dossiers', len(x['dossiers']), 'dossiers suivis'), ('taches', x['taches'], 'tâches ouvertes'),
                                 ('echeances', x['echeances_7j'], 'échéances dans les 7 jours'),
                                 ('heures', (x['minutes'] or 0) / 60.0, 'heures validées cette semaine')):
            if valeur > s[cle]:
                x['alertes'].append({'cle': cle, 'texte': '%s %s (seuil : %d)' % (_nombre(valeur), lib, s[cle])})
        if x['taches_retard']:
            x['alertes'].append({'cle': 'retard', 'texte': '%d tâche(s) en retard' % x['taches_retard']})
    personnes = sorted(gens.values(), key=lambda x: (x['inconnu'], -len(x['alertes']), x['nom'].lower()))
    sans = sorted(({'id': mid, 'nom': matter_display(m)} for mid, m in visibles.items() if not resp.get(mid)),
                  key=lambda d: d['nom'].lower())
    return {'personnes': personnes, 'sans_responsable': sans, 'semaine': (lundi.isoformat(), dimanche.isoformat()), 'temps_tous': temps_tous,
            'seuils': reg['seuils'], 'peut_reaffecter': est_associe(desk, acteur)}


def _nombre(v):
    return ('%.1f' % v).replace('.', ',') if isinstance(v, float) and v != int(v) else '%d' % int(v)


def reaffecter(desk, acteur, data, auth=None):
    """Réaffectation en un geste (administrateur ou associé désigné) : les dossiers choisis passent à la personne choisie, avec leurs tâches
    ouvertes confiées à l'ancien responsable (case « avec leurs tâches », cochée par défaut). Tous les contrôles sont faits pour TOUS les
    dossiers avant la première écriture : la destinataire doit être un membre actif (jamais un confrère désigné) ayant accès à chaque dossier ;
    sinon rien ne change. Les écritures passent par les services existants (``portefeuille5697.definir`` : registre unique ou portefeuille,
    historique ; ``taches5688.update``) ; chaque élément est aussi inscrit au journal de ce module."""
    from . import portefeuille5697 as PF, taches5688
    compte, role = acteur
    ensure_schema(desk)
    if not est_associe(desk, acteur) or not _droit(desk, acteur, 'agenda'):
        raise Stop('collab56121_role')
    connus = _membres(desk, auth)
    vers = str(data.get('vers') or '').strip()
    de = str(data.get('de') or '').strip()
    if vers not in connus:
        raise Stop('collab56121_compte_inconnu')
    if de and de == vers:
        raise Stop('collab56121_meme_personne')
    mids = []
    for k, v in data.items():
        if str(k).startswith('dossier:') and v is True:
            mids.append(str(k)[len('dossier:'):])
    mids += [str(x) for x in (data.get('dossiers') or []) if str(x)]
    mids = list(dict.fromkeys(mids))
    if not mids:
        raise Stop('collab56121_rien_a_reaffecter')
    for mid in mids:
        dossier(desk, acteur, mid)
    from .audiences5688 import can_see
    for mid in mids:
        if not can_see(desk, vers, mid, connus):
            raise Stop('collab56121_destinataire_sans_acces')
    avec_taches = data.get('avec_taches') is not False
    parametres = {'de': de, 'vers': vers, 'd': sorted(mids), 't': avec_taches}
    cle = str(data.get('cle') or '')

    def faire():
        PF.schema(desk)
        faits, taches_faites = [], []
        resp = responsables(desk, set(mids))
        for mid in mids:
            avant = resp.get(mid, '')
            if de and avant and avant != de:
                continue                                     # le dossier a changé de mains depuis l'affichage : on ne le prend pas
            if avant != vers:
                ligne = PF._ligne(desk, mid)                 # noqa: SLF001
                PF.definir(desk, acteur, mid, {'responsable_id': vers}, ligne['version'], 'co121.' + _sha(cle, mid)[:40])
            _journal(desk, compte, 'reaffectation_dossier', mid, mid, {'de': avant, 'vers': vers})
            desk.db.commit()                                 # chaque service suivant ouvre sa propre transaction
            faits.append(mid)
        if avec_taches and faits:
            ancien = {m: (de or resp.get(m, '')) for m in faits}
            for t in taches5688.open_tasks(desk):
                m = str(t.get('matter') or '')
                if m in ancien and ancien[m] and t.get('responsable') == ancien[m] and t.get('statut') in ('a_faire', 'en_cours', 'bloquee'):
                    taches5688.update(desk, {'id': t['id'], 'responsable': vers}, compte, auth)
                    _journal(desk, compte, 'reaffectation_tache', m, t['id'], {'de': t['responsable'], 'vers': vers})
                    desk.db.commit()
                    taches_faites.append(t['id'])
        return {'dossiers': faits, 'taches': taches_faites}

    try:
        out = _executer(desk, compte, cle, 'reaffecter', parametres, faire)
    except Exception:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    desk.audit('collab56121_reaffectation', {'vers': vers, 'dossiers': len(out['dossiers']), 'taches': len(out['taches']), 'par': compte})
    return {**out, 'message': '%d dossier(s) et %d tâche(s) réaffecté(s) à %s.' % (len(out['dossiers']), len(out['taches']), _nom(desk, vers, connus=connus))}


def journal_reaffectations(desk, acteur, limite=30):
    ensure_schema(desk)
    out = []
    per = _perimetre(desk, acteur)
    for r in desk.db.execute("SELECT * FROM collab56121_journal WHERE action IN ('reaffectation_dossier','reaffectation_tache') ORDER BY id DESC LIMIT ?",
                             (int(limite) * 3,)):
        if r['matter'] not in per:
            continue
        out.append({**dict(r), 'details': _charger_json(r['details'], {})})
        if len(out) >= limite:
            break
    return out


# ================================================================================================ file « À décider » et outil de l'IA
def queue_items(desk, prefix='', actor='cabinet', role='administrateur'):
    """File commune « À décider » (``file5651``) : une entrée par demande dont l'acteur peut décider le niveau courant."""
    out = []
    for d in a_valider(desk, (actor, role)):
        out.append({'class': 'validation_interne', 'object': 'co56121:' + d['id'], 'revision': '%s:%d' % (d['id'], d['revision']), 'matter': d['matter'],
                    'when': d['maj_le'], 'title': 'Validation demandée (%s) : %s' % (d['niveau_libelle'] or d['libelle_type'], d['titre']),
                    'consequence': 'Rien ne part au client avant le dernier niveau : décidez dans l’onglet « Équipe » du dossier.',
                    'href': prefix + '/dossier?id=%s&vue=equipe#co121-demande-%s' % (d['matter'], d['id']), 'choices': ('relu', 'reporter')})
    return out


def outil_charge(ctx, args):
    """Outil de lecture ``charge_de_travail`` (registre ``outils56121``) : la répartition vue par l'acteur, sans aucun contenu de dossier."""
    c = charge(ctx.desk, (ctx.owner, ctx.role))
    return {'semaine': c['semaine'], 'personnes': [{'nom': x['nom'], 'dossiers': len(x['dossiers']), 'taches_ouvertes': x['taches'],
                                                   'taches_en_retard': x['taches_retard'], 'echeances_7_jours': x['echeances_7j'],
                                                   'heures_validees_semaine': None if x['minutes'] is None else round(x['minutes'] / 60.0, 1),
                                                   'alertes': [a['texte'] for a in x['alertes']]} for x in c['personnes'] if not x['inconnu']],
            'dossiers_sans_responsable': len(c['sans_responsable'])}


# ================================================================================================ routes
LECTURES = ('charge', 'demandes', 'verrous', 'fil')
ECRITURES = ('demander', 'decider', 'retirer', 'ecrire', 'resoudre', 'liberer', 'reaffecter', 'circuit', 'reglages')
ROLES = ('administrateur', 'avocat', 'assistant')


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    if method != 'POST' or action not in ECRITURES:
        return False
    if action in ('circuit', 'reglages'):
        return role == 'administrateur'
    if action in ('decider', 'reaffecter'):
        return role in ('avocat', 'administrateur')                     # associé désigné, droit « valider » : relus par le service
    return True


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56121/collab/<action>`` — lectures (GET, trois rôles, filtrées par les accès) ; écritures (POST, Origin et CSRF, corps borné,
    clé d'idempotence pour les créations, révision attendue) ; refus lisibles, même 404 pour absent et interdit ; ``no-store``."""
    from .web567 import actor
    a = actor(env)
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in LECTURES + ECRITURES:
            raise Stop('collab56121_route')
        if not allowed(a[1], method, name):
            raise Stop('collab56121_role_admin' if action in ('circuit', 'reglages') else 'collab56121_role')
        ensure_schema(desk)
        if method in ('GET', 'HEAD'):
            if action == 'charge':
                return _sortie(charge(desk, a, auth))
            if action == 'demandes':
                mid = str(args.get('dossier') or '')
                if mid:
                    dossier(desk, a, mid)
                return _sortie({'demandes': [{k: v for k, v in d.items() if k != 'texte'} for d in demandes(desk, a, mid or None)]})
            if action == 'verrous':
                mid = str(args.get('dossier') or '')
                if mid:
                    dossier(desk, a, mid)
                return _sortie({'verrous': verrous(desk, a, mid or None)})
            dossier(desk, a, args.get('dossier'))
            return _sortie({'fil': fil(desk, a, str(args.get('dossier')))})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > MAX_CORPS:
            raise Stop('collab56121_requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        fn = {'demander': demander, 'decider': decider, 'ecrire': ecrire, 'reaffecter': reaffecter, 'circuit': enregistrer_circuit,
              'reglages': enregistrer_reglages}.get(action)
        if fn is not None:
            return _sortie(fn(desk, a, data, auth))
        return _sortie({'retirer': retirer, 'resoudre': resoudre, 'liberer': liberer_verrou}[action](desk, a, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('introuvable', 'dossier_reserve'):
            code = 'collab56121_introuvable'
        statut = STATUTS.get(code, '422 Unprocessable Entity')
        texte = MESSAGES.get(code)
        if texte is None:
            try:
                from .erreurs5634 import explain
                texte = explain(code)
            except Exception:   # noqa: BLE001
                texte = 'Action impossible.'
        return _sortie({'error': code, 'message': texte}, statut)

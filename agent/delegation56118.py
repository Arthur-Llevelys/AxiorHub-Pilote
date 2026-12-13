"""5.6.118 (lot K2 — N04) : serveur et ExApp — une étape du navigateur supervisé est CONFIÉE à un poste appairé.

Le serveur (Ubuntu, Docker) et l'ExApp Nextcloud n'ont ni navigateur, ni certificats, ni le disque de l'avocat. Une étape navigateur
demandée depuis le serveur (lancement du navigateur supervisé, étape « navigateur » d'une mission, plan de l'assistant) devient une
**étape déléguée** (``delegation56118_etapes``) : elle est confiée à UN poste associé et joignable, ou elle **attend** (« En attente d'un
poste connecté ») — jamais un échec, jamais une exécution sur le serveur.

Canal choisi : **tirage HTTPS signé par la clé du poste**, au-dessus du contrat du compagnon (``poste56109`` : appairage, ordres signés,
bail, reçus). Ni la liaison chiffrée entre postes (``liaison56103``) ni la synchronisation signée (``sync56108``) ne conviennent comme
transport : elles relient des POSTES d'un même réseau (écoute d'un port sur le poste, découverte locale, SPAKE2), alors qu'ici le serveur
ne doit jamais se connecter au poste et que le poste peut être hors du réseau du cabinet. On réutilise en revanche leur **identité** : la
clé Ed25519 du coffre (``liaison56103.identite``), déjà enregistrée par l'appairage du compagnon ; aucun troisième système d'identité.

Protocole (``/compagnon56118/<route>`` sur le serveur, POST JSON, HTTPS ; le poste appelle, le serveur répond) :

- ``identite`` : clé publique et empreinte du serveur (le poste les compare à l'empreinte affichée par le serveur) ;
- ``associer`` : code court de l'appairage + preuve de possession de la clé du poste (``poste56109.associer``) ; l'avocat approuve ensuite
  l'empreinte du poste dans sa session du serveur (``poste56109.approuver``) ;
- ``battement``, ``controle``, ``recu`` : **enveloppe signée** par la clé du poste associé (route, poste, séquence strictement croissante,
  horodatage à cinq minutes près, corps) ; un poste révoqué, non approuvé ou inconnu ne reçoit RIEN. Le battement met à jour ``vu_le``,
  reprend les étapes en attente (attribution au poste qui se manifeste, sans doublon : bail + rapprochement) et rend les ordres signés
  destinés à CE poste, les annulations, et l'état des étapes de la personne (les autres postes voient l'état et les reçus) ;
- ``controle`` : relu par le poste juste avant l'effet et pendant l'exécution (étape toujours confiée, accord de mission toujours valable) ;
- ``recu`` : reçu signé du poste (``confirme`` / ``refuse`` / ``a_rapprocher``), enregistré une fois (``poste56109.enregistrer_recu``).

Côté poste (``tirer``, fil du service web du poste, ``demarrer_compagnon``) : chaque ordre est vérifié (``poste56109.verifier_ordre`` avec la
clé du serveur enregistrée à l'association, jamais celle jointe à l'ordre), le **consentement** de la personne est demandé sur le poste
(une fois par accord de mission quand il existe, sinon une fois par mission), puis l'étape s'exécute dans le navigateur supervisé du poste
sous une **autorisation locale bornée** à l'ordre (sites exacts, échéance de l'ordre) ; une annulation, une révocation de l'accord ou du
poste révoque cette autorisation : le navigateur s'arrête au pas suivant. Le reçu dit ce qui est vrai : terminé → « confirmé », refus ou
ordre expiré avant tout effet → « refusé », tout autre arrêt → « à rapprocher » (jamais rejoué).

Aucun cookie, mot de passe, PIN, jeton, adresse DevTools ni contenu de pièce dans un ordre, un reçu ou une enveloppe (``_sans_secret``).
Transport : ``urllib`` présenté à la passerelle des sorties (``passerelle5689.presenter``) ; injectable pour les essais (aucun réseau).
"""
from datetime import timedelta
import hashlib
import json
import re
import secrets
import ssl
import threading
import time
import urllib.parse

from .common import Stop

VERSION = 'delegation56118/1'
PREFIXE_ROUTE = '/compagnon56118/'
ROUTES = ('identite', 'associer', 'battement', 'controle', 'recu')
SIGNEES = ('battement', 'controle', 'recu')
ROUTES += ('connexion_recue',)   # 5.6.120 (lot S3) : connexion Microsoft faite sur le poste, transmise chiffrée au serveur (transfert_poste56120)
SIGNEES += ('connexion_recue',)
ROUTES += ('ia_etat', 'ia_demande', 'ia_resultat')   # 5.6.121 (lot P12, PL6) : moteur d'IA du serveur utilisé par un poste trop faible (moteur_serveur56121)
SIGNEES += ('ia_etat', 'ia_demande', 'ia_resultat')
CORPS_MAX = 64 * 1024
FENETRE_SECONDES = 300               # horodatage d'une enveloppe : à cinq minutes près
JOIGNABLE_SECONDES = 300             # même seuil que ``poste56109.etat_delegation``
DUREE_ORDRE_MINUTES = 240            # le consentement sur le poste peut prendre du temps ; au-delà, l'ordre expire sans effet
GRACE_RECU_SECONDES = 600            # après l'échéance d'un ordre remis, délai laissé à un reçu tardif avant « à rapprocher »
INTERVALLE_TIRAGE = 20.0
MAX_TACHE = 2000

SCHEMA = '''
CREATE TABLE IF NOT EXISTS delegation56118_etapes(id TEXT PRIMARY KEY, utilisateur TEXT NOT NULL, role TEXT NOT NULL, mission TEXT NOT NULL DEFAULT '',
  accord TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', tache TEXT NOT NULL, site TEXT NOT NULL DEFAULT '', domaines TEXT NOT NULL DEFAULT '[]',
  etat TEXT NOT NULL, etat_poste TEXT NOT NULL DEFAULT '', poste TEXT NOT NULL DEFAULT '', poste_libelle TEXT NOT NULL DEFAULT '', nonce TEXT NOT NULL DEFAULT '',
  envoi TEXT NOT NULL DEFAULT '', expire TEXT NOT NULL DEFAULT '', livre_le TEXT NOT NULL DEFAULT '', recu TEXT NOT NULL DEFAULT '{}',
  motif TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL, cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, UNIQUE(utilisateur, cle));
CREATE INDEX IF NOT EXISTS delegation56118_etapes_etat ON delegation56118_etapes(utilisateur, etat);
CREATE INDEX IF NOT EXISTS delegation56118_etapes_mission ON delegation56118_etapes(mission);
CREATE TABLE IF NOT EXISTS delegation56118_compagnons(poste TEXT PRIMARY KEY, sequence INTEGER NOT NULL DEFAULT 0, version TEXT NOT NULL DEFAULT '',
  vu_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS delegation56118_lien(id INTEGER PRIMARY KEY CHECK(id=1), serveur_url TEXT NOT NULL, serveur_id TEXT NOT NULL, cle_serveur TEXT NOT NULL,
  poste TEXT NOT NULL, etat TEXT NOT NULL, sequence INTEGER NOT NULL DEFAULT 0, vue TEXT NOT NULL DEFAULT '[]', dernier_contact TEXT NOT NULL DEFAULT '',
  motif TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS delegation56118_a_executer(nonce TEXT PRIMARY KEY, operation TEXT NOT NULL, mission TEXT NOT NULL DEFAULT '',
  accord TEXT NOT NULL DEFAULT '', tache TEXT NOT NULL, site TEXT NOT NULL DEFAULT '', domaines TEXT NOT NULL DEFAULT '[]', expire TEXT NOT NULL,
  ordre TEXT NOT NULL, etat TEXT NOT NULL, par TEXT NOT NULL DEFAULT '', role TEXT NOT NULL DEFAULT '', autorisation TEXT NOT NULL DEFAULT '',
  seance TEXT NOT NULL DEFAULT '', recu TEXT NOT NULL DEFAULT '', recu_envoye INTEGER NOT NULL DEFAULT 0, motif TEXT NOT NULL DEFAULT '',
  cree_le TEXT NOT NULL, maj_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS delegation56118_consentements(cle TEXT PRIMARY KEY, serveur TEXT NOT NULL, mission TEXT NOT NULL DEFAULT '',
  accord TEXT NOT NULL DEFAULT '', par TEXT NOT NULL, role TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
'''
TABLES = ('delegation56118_etapes', 'delegation56118_compagnons', 'delegation56118_lien', 'delegation56118_a_executer', 'delegation56118_consentements')

# Réversibilité (``export5688.MODULES_DECLARANTS``) : les étapes déléguées sont un état des missions ; le reste est technique ou propre au poste.
EXPORT = (('missions', 'etapes_confiees_a_un_poste', 'delegation56118_etapes', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = (
    ('delegation56118_compagnons', 'Suivi technique des postes compagnons (séquence anti-rejeu, dernier battement), sans contenu propre au cabinet.'),
    ('delegation56118_lien', 'Lien de ce poste avec le serveur du cabinet (adresse et clé publique) : un nouvel appairage est demandé après restauration.'),
    ('delegation56118_a_executer', 'Ordres reçus par ce poste et reçus en attente d’envoi : états transitoires du compagnon, jamais réactivés ailleurs.'),
    ('delegation56118_consentements', 'Consentements donnés sur ce poste à des missions du serveur : propres à cet appareil, jamais repris ailleurs.'),
)

ETATS = {'attente_poste': 'En attente d’un poste connecté', 'a_choisir': 'Poste à choisir', 'confiee': 'Confiée à %s',
         'confirme': 'Reçu : confirmé', 'refuse': 'Reçu : refusé', 'a_rapprocher': 'Reçu : à rapprocher', 'annulee': 'Annulée'}
ETATS_POSTE = {'a_consentir': 'en attente de votre accord sur le poste', 'pret': 'acceptée sur le poste', 'en_cours': 'en cours sur le poste'}
MESSAGES = {
    'attente_poste': 'Cette étape nécessite un poste connecté : elle attend qu’un poste appairé se manifeste. Rien n’est exécuté sur le serveur.',
    'a_choisir': 'Plusieurs postes sont connectés : choisissez celui qui exécute cette étape.',
    'confiee': 'Un seul poste exécute cette étape ; les autres voient son état et son reçu.',
    'a_rapprocher': 'Le poste n’a pas confirmé le résultat : vérifiez sur le site avant de refaire quoi que ce soit. Rien n’est rejoué automatiquement.',
    'annulee': 'Étape annulée : le poste arrête au prochain pas.',
    'demandee': 'Étape confiée au poste « %s ».', 'en_attente': 'Cette étape nécessite un poste connecté : elle attend qu’un poste appairé se manifeste.',
    'choisir': 'Plusieurs postes sont connectés : choisissez celui qui exécute cette étape.',
    'poste_non_joignable': 'Ce poste ne s’est pas manifesté récemment : choisissez un poste connecté.',
    'etape_introuvable': 'Étape introuvable, ou action non permise.', 'etape_terminee': 'Cette étape est déjà terminée.',
    'tache_invalide': 'Décrivez la tâche en quelques mots (5 à 2000 caractères).',
    'adresse_serveur_invalide': 'Adresse du serveur invalide : indiquez l’adresse https du serveur du cabinet.',
    'empreinte_serveur_differente': 'L’empreinte du serveur ne correspond pas à celle affichée par le serveur : rien n’a été relié.',
    'serveur_injoignable': 'Serveur du cabinet injoignable : réessayez plus tard.',
    'poste_relie': 'Poste relié : comparez maintenant son empreinte dans la session du serveur et approuvez-la.',
    'consentement_donne': 'Accord donné : l’étape démarre dans le navigateur supervisé de ce poste.',
    'consentement_refuse': 'Étape refusée : le serveur en est informé ; rien n’a été fait.',
    'ordre_introuvable': 'Demande du serveur introuvable ou déjà traitée.',
}
MOTIFS_POSTE = {'poste_inconnu', 'poste_non_approuve', 'poste_revoque'}


# ======================================================================================== outils
def _P():
    from . import poste56109
    return poste56109


def ensure_schema(desk):
    existants = {r[0] for r in desk.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if any(t not in existants for t in TABLES):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()
    _P().ensure_schema(desk)


def _presentes(desk):
    """Lecture seule (affichage, GET) : les tables existent-elles ? Aucune n'est créée pendant un affichage."""
    try:
        return desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='delegation56118_lien'").fetchone() is not None
    except Exception:   # noqa: BLE001
        return False


def _rows(desk, sql, args=()):
    return [dict(r) for r in _curseur(desk).execute(sql, args).fetchall()]


def _row(desk, sql, args=()):
    r = _curseur(desk).execute(sql, args).fetchone()
    return dict(r) if r else None


def _curseur(desk):
    import sqlite3
    if desk.db.row_factory is None:
        desk.db.row_factory = sqlite3.Row
    return desk.db


def _json(texte, defaut):
    try:
        v = json.loads(texte or '')
    except (TypeError, ValueError):
        return defaut
    return v if isinstance(v, type(defaut)) else defaut


def _texte(v, maximum):
    v = re.sub(r'\s+', ' ', str(v or '')).strip()
    return v[:maximum]


def _hote(site):
    s = str(site or '').strip().lower()
    if '://' in s:
        s = urllib.parse.urlsplit(s).hostname or ''
    s = s[4:] if s.startswith('www.') else s
    return s if re.fullmatch(r'[a-z0-9.-]{3,253}', s or '') and '.' in s else ''


def _inscrire(desk, mission, kind, detail):
    if not mission:
        return
    try:
        from . import missions567
        missions567._inscrire(desk, mission, kind, detail)
    except Exception:   # noqa: BLE001 — le journal de la mission ne bloque jamais la délégation
        pass


def _libelle(row):
    return str(row.get('libelle') or '').strip() or ('Poste ' + str(row.get('id') or '')[:8])


# ======================================================================================== serveur : postes et étapes
def postes(desk, compte):
    """Postes associés de la personne, avec leur joignabilité (battement de moins de cinq minutes)."""
    P = _P()
    if desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='poste56109_postes'").fetchone() is None:
        return []
    maintenant = P._maintenant().timestamp()
    out = []
    for r in _rows(desk, "SELECT id, libelle, etat, vu_le FROM poste56109_postes WHERE utilisateur=? AND etat IN ('associe','a_approuver') ORDER BY cree_le",
                   (compte,)):
        joignable = r['etat'] == 'associe' and bool(r['vu_le']) and maintenant - P._ts(r['vu_le']) < JOIGNABLE_SECONDES
        out.append({'id': r['id'], 'court': r['id'][:8], 'libelle': _libelle(r), 'etat': r['etat'], 'joignable': joignable, 'vu_le': r['vu_le']})
    return out


def postes_prets(desk, compte):
    return [p for p in postes(desk, compte) if p['joignable']]


def _controle_accord(desk, row):
    """Accord de mission (s'il existe) relu MAINTENANT pour l'opération « navigateur » et le site : '' (couvert) ou le motif."""
    if not row['accord']:
        return ''
    from . import accord56118 as A
    try:
        A.controler(desk.db, row['accord'], 'navigateur', row['site'] or '', desk=desk, acteur=(row['utilisateur'], row['role']))
    except A.HorsPerimetre as ex:
        A.demander_extension(desk.db, row['accord'], ex.extension)
        return 'hors_perimetre'
    except Stop as ex:
        return str(ex).split(':')[0] or 'accord_revoque'
    return ''


def demander(desk, acteur, tache, site='', dossier='', mission='', accord='', cle='', poste=''):
    """Étape navigateur demandée sur le serveur : enregistrée puis confiée au poste prêt (ou mise en attente). Même clé → même étape."""
    P = _P()
    ensure_schema(desk)
    compte, role = acteur
    tache = _texte(tache, MAX_TACHE)
    if len(tache) < 5 or any(ord(c) < 32 for c in tache):
        raise Stop('tache_invalide')
    site = _hote(site)
    cle = str(cle or '') or ('dlg-' + secrets.token_hex(12))
    if not P.CLE.match(cle):
        raise Stop('cle_requise')
    existant = _row(desk, 'SELECT * FROM delegation56118_etapes WHERE utilisateur=? AND cle=?', (compte, cle))
    if existant:
        if (existant['tache'], existant['site'], existant['mission']) != (tache, site, str(mission or '')):
            raise Stop('cle_reutilisee')
        return {**vue_etape(existant), 'rejoue': True}
    domaines = [site] if site else []
    if not domaines and accord:
        try:
            from . import accord56118 as A
            lu = A.etat_navigateur(desk, accord, compte, role)
            domaines = list((lu or {}).get('domaines') or [])
        except Exception:   # noqa: BLE001 — l'accord sera relu à l'attribution (échec fermé : aucun site)
            domaines = []
    if not domaines and not accord:
        try:
            from . import navigateur5673 as nv
            domaines = list(nv.sites(desk))
        except Exception:   # noqa: BLE001
            domaines = []
    ident, quand = 'dlg-' + secrets.token_hex(12), P._iso()
    desk.db.execute('INSERT INTO delegation56118_etapes(id,utilisateur,role,mission,accord,dossier,tache,site,domaines,etat,cle,cree_le,maj_le) '
                    "VALUES(?,?,?,?,?,?,?,?,?,'attente_poste',?,?,?)",
                    (ident, compte, role, str(mission or '')[:64], str(accord or '')[:64], str(dossier or '')[:80], tache, site,
                     json.dumps(sorted(set(domaines))[:20]), cle, quand, quand))
    _inscrire(desk, mission, 'delegation56118_demandee', {'etape': ident, 'site': site})
    desk.db.commit()
    desk.audit('delegation56118_demandee', {'etape': ident, 'mission': str(mission or '')[:64], 'par': str(compte)[:120]})
    row = _row(desk, 'SELECT * FROM delegation56118_etapes WHERE id=?', (ident,))
    return vue_etape(attribuer(desk, row, poste))


def attribuer(desk, row, poste=''):
    """Confie l'étape à UN poste prêt : celui demandé, ou le seul prêt ; plusieurs prêts → « Poste à choisir » ; aucun → attente."""
    P = _P()
    if row['etat'] not in ('attente_poste', 'a_choisir'):
        return row
    motif = _controle_accord(desk, row)
    if motif:
        return _changer(desk, row, 'annulee', motif=motif)
    prets = postes_prets(desk, row['utilisateur'])
    if poste:
        choisi = [p for p in prets if p['id'].startswith(str(poste)[:64])]
        if not choisi:
            raise Stop('poste_non_joignable')
    elif len(prets) == 1:
        choisi = prets
    elif len(prets) > 1:
        return _changer(desk, row, 'a_choisir')
    else:
        return _changer(desk, row, 'attente_poste')
    p = choisi[0]
    consigne = {'tache': row['tache'], 'site': row['site'], 'accord': row['accord'], 'dossier': row['dossier']}
    try:
        envoi = P.emettre_ordre(desk, (row['utilisateur'], row['role']), p['id'], row['id'], row['mission'], _json(row['domaines'], []), ['navigateur'],
                                duree_minutes=DUREE_ORDRE_MINUTES, consigne=consigne)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('ordre_en_cours', 'operation_tenue_par_un_autre_poste'):
            return row                         # déjà confiée ailleurs : aucun second ordre
        if code == 'ordre_a_rapprocher':
            return _changer(desk, row, 'a_rapprocher', motif='ordre_sans_recu')
        raise
    return _changer(desk, row, 'confiee', poste=p['id'], poste_libelle=p['libelle'], nonce=envoi['ordre']['nonce'], envoi=json.dumps(envoi, ensure_ascii=False),
                    expire=envoi['ordre']['expire'], livre_le='', etat_poste='', motif='')


def _changer(desk, row, etat, **champs):
    P = _P()
    champs = {k: v for k, v in champs.items() if k in ('poste', 'poste_libelle', 'nonce', 'envoi', 'expire', 'livre_le', 'etat_poste', 'motif', 'recu')}
    if etat == row['etat'] and all(row.get(k) == v for k, v in champs.items()):
        return row
    sets = ', '.join('%s=?' % k for k in champs)
    desk.db.execute('UPDATE delegation56118_etapes SET etat=?, maj_le=?%s WHERE id=?' % ((', ' + sets) if sets else ''),
                    (etat, P._iso(), *champs.values(), row['id']))
    if etat != row['etat']:
        _inscrire(desk, row['mission'], 'delegation56118_' + etat, {'etape': row['id'], 'poste': str(champs.get('poste_libelle') or row.get('poste_libelle') or '')[:80],
                                                                    'motif': str(champs.get('motif') or '')[:60]})
    desk.db.commit()
    return _row(desk, 'SELECT * FROM delegation56118_etapes WHERE id=?', (row['id'],))


def _etape(desk, acteur, ident):
    ensure_schema(desk)
    compte, role = acteur
    row = _row(desk, 'SELECT * FROM delegation56118_etapes WHERE id=?', (str(ident or '')[:64],))
    if not row or (row['utilisateur'] != compte and role != 'administrateur'):
        raise Stop('etape_introuvable')
    return row


def choisir_poste(desk, acteur, ident, poste):
    row = _etape(desk, acteur, ident)
    if row['etat'] not in ('attente_poste', 'a_choisir'):
        raise Stop('etape_terminee')
    return vue_etape(attribuer(desk, row, poste))


def annuler(desk, acteur, ident):
    """Annulation par la personne : une étape remise au poste y est arrêtée au prochain pas (annulation rendue au battement)."""
    P = _P()
    row = _etape(desk, acteur, ident)
    if row['etat'] in ('confirme', 'refuse', 'a_rapprocher', 'annulee'):
        raise Stop('etape_terminee')
    if row['nonce'] and not row['livre_le']:
        desk.db.execute("UPDATE poste56109_ordres SET etat='annule', maj_le=? WHERE nonce=? AND etat='emis'", (P._iso(), row['nonce']))
    desk.audit('delegation56118_annulee', {'etape': row['id'], 'par': str(acteur[0])[:120]})
    return vue_etape(_changer(desk, row, 'annulee', motif='annulee_par_la_personne'))


def apres_revocation(desk, poste_id):
    """Poste révoqué (``poste56109.revoquer_poste``) : une étape qu'il n'a pas reçue revient en attente (ordre annulé, aucun doublon possible) ;
    une étape déjà remise devient « à rapprocher » (effet incertain)."""
    P = _P()
    ensure_schema(desk)
    for row in _rows(desk, "SELECT * FROM delegation56118_etapes WHERE poste=? AND etat='confiee'", (poste_id,)):
        if row['livre_le']:
            desk.db.execute("UPDATE poste56109_ordres SET etat='a_rapprocher', maj_le=? WHERE nonce=? AND etat='emis'", (P._iso(), row['nonce']))
            _changer(desk, row, 'a_rapprocher', motif='poste_revoque')
        else:
            desk.db.execute("UPDATE poste56109_ordres SET etat='annule', maj_le=? WHERE nonce=? AND etat='emis'", (P._iso(), row['nonce']))
            _changer(desk, row, 'attente_poste', poste='', poste_libelle='', nonce='', envoi='', expire='', etat_poste='', motif='poste_revoque')


def reprendre(desk, compte):
    """Un poste s'est manifesté : les étapes en attente de la personne sont attribuées (dans l'ordre de demande)."""
    for row in _rows(desk, "SELECT * FROM delegation56118_etapes WHERE utilisateur=? AND etat IN ('attente_poste','a_choisir') ORDER BY cree_le LIMIT 20",
                     (compte,)):
        try:
            attribuer(desk, row)
        except Stop:
            continue


def _expirer(desk, row):
    """Ordre confié dont l'échéance est passée : jamais remis → annulé puis réattribué ; remis sans reçu → « à rapprocher » après un délai."""
    P = _P()
    fin = P._ts(row['expire'])
    maintenant = P._maintenant().timestamp()
    if not fin or fin > maintenant:
        return row
    if not row['livre_le']:
        desk.db.execute("UPDATE poste56109_ordres SET etat='annule', maj_le=? WHERE nonce=? AND etat='emis'", (P._iso(), row['nonce']))
        row = _changer(desk, row, 'attente_poste', poste='', poste_libelle='', nonce='', envoi='', expire='', etat_poste='', motif='ordre_expire')
        return attribuer(desk, row)
    if fin + GRACE_RECU_SECONDES <= maintenant:
        desk.db.execute("UPDATE poste56109_ordres SET etat='a_rapprocher', maj_le=? WHERE nonce=? AND etat='emis'", (P._iso(), row['nonce']))
        return _changer(desk, row, 'a_rapprocher', motif='ordre_sans_recu')
    return row


def vue_etape(row):
    """État public d'une étape (sans ordre, sans signature, sans clé)."""
    etat = row['etat']
    libelle = ETATS.get(etat, etat)
    if etat == 'confiee':
        libelle = libelle % row['poste_libelle']
    recu = _json(row.get('recu'), {})
    message = MESSAGES.get(etat, '')
    precision = ETATS_POSTE.get(row.get('etat_poste') or '', '') if etat == 'confiee' else ''
    return {'id': row['id'], 'etat': etat, 'libelle': libelle, 'precision': precision, 'message': message, 'poste': row['poste_libelle'],
            'tache': row['tache'][:160], 'site': row['site'], 'mission': row['mission'], 'motif': row['motif'],
            'recu': {'etat': recu.get('etat', ''), 'le': recu.get('le', '')} if recu else {}, 'maj_le': row['maj_le'],
            'actions': (['annuler'] if etat in ('attente_poste', 'a_choisir', 'confiee') else []) + (['choisir'] if etat == 'a_choisir' else [])}


def etapes(desk, compte, mission=None, limite=10):
    if not _presentes(desk):
        return []
    if mission is not None:
        rows = _rows(desk, 'SELECT * FROM delegation56118_etapes WHERE mission=? ORDER BY cree_le DESC LIMIT ?', (str(mission), int(limite)))
    else:
        rows = _rows(desk, 'SELECT * FROM delegation56118_etapes WHERE utilisateur=? ORDER BY cree_le DESC LIMIT ?', (compte, int(limite)))
    return [vue_etape(r) for r in rows]


def etat_serveur(desk, acteur):
    """Serveur : postes de la personne (libellé, joignable) et étapes récentes — affiché dans la page du navigateur et la section du poste."""
    compte = acteur[0]
    liste = postes(desk, compte)
    return {'postes': [{k: p[k] for k in ('court', 'libelle', 'etat', 'joignable')} for p in liste], 'etapes': etapes(desk, compte),
            'pret': any(p['joignable'] for p in liste)}


def pour_carte(desk, mission_row):
    """Bloc de la carte d'une mission : étapes confiées à un poste (état réel, poste, reçu). ``None`` s'il n'y en a pas."""
    if not _presentes(desk):
        return None
    liste = etapes(desk, '', mission=mission_row['id'], limite=5)
    return {'etapes': liste} if liste else None


# ======================================================================================== serveur : routes du compagnon (sans session)
_ECHECS = {}
_ECHECS_VERROU = threading.Lock()


def _trop_d_echecs(ip, noter=False):
    maintenant = time.monotonic()
    with _ECHECS_VERROU:
        liste = [t for t in _ECHECS.get(ip, []) if maintenant - t < 600]
        if noter:
            liste.append(maintenant)
        _ECHECS[ip] = liste[-50:]
        if len(_ECHECS) > 2000:                  # mémoire bornée : les adresses les plus anciennes sont oubliées
            for vieille in sorted(_ECHECS, key=lambda k: (_ECHECS[k] or [0])[-1])[:1000]:
                _ECHECS.pop(vieille, None)
        return len(liste) >= 10


def verifier_enveloppe(desk, route, data):
    """Enveloppe signée par la clé d'un poste ASSOCIÉ : route, séquence strictement croissante, horodatage à cinq minutes près."""
    P = _P()
    env, signature = data.get('enveloppe'), data.get('signature')
    if not isinstance(env, dict) or set(env) != {'route', 'poste', 'sequence', 'le', 'corps'} or not isinstance(signature, str):
        raise Stop('enveloppe_invalide')
    if env['route'] != route or not isinstance(env['corps'], dict) or not isinstance(env['sequence'], int) or isinstance(env['sequence'], bool):
        raise Stop('enveloppe_invalide')
    P._sans_secret(env['corps'])
    poste = _row(desk, 'SELECT * FROM poste56109_postes WHERE id=?', (str(env['poste'] or '')[:64],))
    if not poste or poste['etat'] not in ('associe', 'a_approuver', 'revoque') or not poste['cle_publique']:
        raise Stop('poste_inconnu')
    if not P._verifier_signature(poste['cle_publique'], signature, P._canon(env)):
        raise Stop('signature_invalide')
    if poste['etat'] == 'revoque':
        raise Stop('poste_revoque')
    if poste['etat'] != 'associe':
        raise Stop('poste_non_approuve')
    if abs(P._maintenant().timestamp() - P._ts(env['le'])) > FENETRE_SECONDES:
        raise Stop('horloge_decalee')
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        desk.db.execute('INSERT OR IGNORE INTO delegation56118_compagnons(poste, sequence) VALUES(?, 0)', (poste['id'],))
        n = desk.db.execute('UPDATE delegation56118_compagnons SET sequence=?, vu_le=? WHERE poste=? AND sequence<?',
                            (env['sequence'], P._iso(), poste['id'], env['sequence'])).rowcount
        if not n:
            raise Stop('enveloppe_rejouee')
        desk.db.execute('UPDATE poste56109_postes SET vu_le=? WHERE id=?', (P._iso(), poste['id']))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    poste['vu_le'] = P._iso()
    return poste, env['corps']


def battement(desk, poste, corps):
    """Battement d'un poste associé : reprise des étapes en attente, ordres qui lui sont destinés, annulations, état des étapes."""
    P = _P()
    compte = poste['utilisateur']
    etats = corps.get('etats') if isinstance(corps.get('etats'), dict) else {}
    for row in _rows(desk, "SELECT * FROM delegation56118_etapes WHERE utilisateur=? AND etat='confiee' AND expire<>'' AND expire<?",
                     (compte, P._iso())):
        _expirer(desk, row)                       # ordres échus de la personne (tous postes) : réattribués ou « à rapprocher », jamais refaits
    reprendre(desk, compte)
    ordres, annulations = [], []
    veille = P._iso(P._maintenant() - timedelta(days=1))
    for row in _rows(desk, "SELECT * FROM delegation56118_etapes WHERE poste=? AND nonce<>'' AND (etat='confiee' OR (etat='annulee' AND livre_le<>'' "
                     "AND maj_le>?)) ORDER BY cree_le LIMIT 50", (poste['id'], veille)):
        if row['etat'] == 'annulee':             # annulation rendue au poste qui a reçu l'ordre : il arrête au prochain pas
            annulations.append(row['nonce'])
            continue
        motif = _controle_accord(desk, row)
        if motif:                                         # accord révoqué, en pause ou expiré : le prochain effet est arrêté
            if row['livre_le']:
                annulations.append(row['nonce'])
            _changer(desk, row, 'annulee', motif=motif)
            continue
        row = _expirer(desk, row)
        if row['etat'] != 'confiee' or row['poste'] != poste['id']:
            continue
        signale = str(etats.get(row['nonce']) or '')
        if signale in ETATS_POSTE and signale != row['etat_poste']:
            row = _changer(desk, row, 'confiee', etat_poste=signale)
        if not row['livre_le']:
            row = _changer(desk, row, 'confiee', livre_le=P._iso())
        ordres.append(_json(row['envoi'], {}))
    vue = [{'id': x['id'][:12], 'libelle': x['libelle'], 'precision': x['precision'], 'tache': x['tache'][:80], 'site': x['site']}
           for x in etapes(desk, compte, limite=10)]
    try:   # 5.6.120 (lot S3) : demandes de connexion Microsoft du serveur, signées par le serveur, à faire sur ce poste
        from .transfert_poste56120 import pour_poste
        connexions = pour_poste(desk, poste)
    except Exception:   # noqa: BLE001 — le battement reste rendu ; la demande sera relivrée au battement suivant
        connexions = []
    return {'version': VERSION, 'etat': 'associe', 'ordres': ordres[:10], 'annulations': annulations[:20], 'etapes': vue, 'connexions': connexions}


def controle(desk, poste, corps):
    """Relu par le poste juste avant l'effet : étape toujours confiée à CE poste et accord valable."""
    nonce = str(corps.get('nonce') or '')[:64]
    row = _row(desk, 'SELECT * FROM delegation56118_etapes WHERE nonce=?', (nonce,))
    if not row or row['poste'] != poste['id']:
        return {'valide': False, 'motif': 'etape_introuvable'}
    if row['etat'] != 'confiee':
        return {'valide': False, 'motif': row['motif'] or row['etat']}
    motif = _controle_accord(desk, row)
    if motif:
        _changer(desk, row, 'annulee', motif=motif)
        return {'valide': False, 'motif': motif}
    return {'valide': True}


def deposer_recu(desk, poste, corps):
    """Reçu signé du poste : enregistré une fois (idempotent) ; l'étape prend l'état du reçu, sans secret ni contenu."""
    P = _P()
    envoi = corps.get('envoi') if isinstance(corps.get('envoi'), dict) else {}
    recu = envoi.get('recu') if isinstance(envoi.get('recu'), dict) else {}
    if recu.get('appareil') != poste['id']:
        raise Stop('recu_invalide')
    row = _row(desk, 'SELECT * FROM delegation56118_etapes WHERE nonce=?', (str(recu.get('nonce') or '')[:64],))
    try:
        out = P.enregistrer_recu(desk, envoi)
    except Stop as ex:
        if str(ex).split(':')[0] == 'recu_deja_enregistre' and row:   # reçu tardif d'un ordre déjà rapproché : gardé pour information
            info = _json(row['recu'], {})
            if not info.get('tardif'):
                info.update(tardif={'etat': str(recu.get('etat') or '')[:20], 'le': str(recu.get('le') or '')[:40]})
                _changer(desk, row, row['etat'], recu=json.dumps(info, ensure_ascii=False))
            return {'etat': row['etat'], 'tardif': True}
        raise
    if row and not out.get('rejoue'):
        public = {'etat': out['etat'], 'le': str(recu.get('le') or '')[:40],
                  'resume': {k: v for k, v in (recu.get('resume') or {}).items() if k in ('seance_etat', 'fichiers', 'motif')}}
        _changer(desk, row, out['etat'], recu=json.dumps(public, ensure_ascii=False), etat_poste='',
                 motif=str((recu.get('resume') or {}).get('motif') or '')[:60])
        desk.audit('delegation56118_recu', {'etape': row['id'], 'etat': out['etat'], 'poste': poste['id'][:8]})
        try:   # 5.6.118 (lot O, cas 3) : une formalité en mission relance seulement le contrôle de son récapitulatif
            from .formalite_mission56118 import apres_recu
            apres_recu(desk, row['id'])
        except Exception:   # noqa: BLE001 — le reçu est enregistré ; la mission se relance aussi par une correction ciblée
            pass
    return out


def identite_serveur(desk):
    from .liaison56103 import empreinte_lisible
    P = _P()
    ident = P._identite(desk.c['state_dir'])
    return {'serveur': ident.id, 'cle_serveur': P._b64(ident.cle_signature), 'empreinte_serveur': empreinte_lisible(ident.id)}


def associer_par_code(desk, data):
    """Le poste a saisi le code court affiché par le serveur ; l'association attend ensuite l'approbation de son empreinte."""
    P = _P()
    P.ensure_schema(desk)
    code = str(data.get('code') or '')[:20]
    demande = data.get('demande') if isinstance(data.get('demande'), dict) else {}
    code_h = hashlib.sha256(('56109|' + code).encode()).hexdigest()
    row = _row(desk, "SELECT utilisateur FROM poste56109_postes WHERE code_h=? AND etat='en_attente'", (code_h,))
    if not row:
        raise Stop('code_d_appairage_invalide_ou_expire')
    out = P.associer(desk, (row['utilisateur'], ''), code, demande)
    return {**out, **identite_serveur(desk)}


STATUTS = {'poste_inconnu': '403 Forbidden', 'poste_revoque': '403 Forbidden', 'poste_non_approuve': '403 Forbidden', 'signature_invalide': '403 Forbidden',
           'enveloppe_rejouee': '409 Conflict', 'horloge_decalee': '409 Conflict', 'recu_deja_enregistre': '409 Conflict', 'bail_perime': '409 Conflict',
           'trop_de_tentatives': '429 Too Many Requests'}
try:   # 5.6.121 (lot P12, PL6) : refus lisibles du moteur du serveur (file pleine, plafond du poste, compte sans droit…)
    from .moteur_serveur56121 import STATUTS as _STATUTS_IA
    STATUTS.update(_STATUTS_IA)
except ImportError:   # pragma: no cover
    pass


def route_compagnon(desk, env, path, origin):
    """Filtre WSGI de ``/compagnon56118/`` : POST JSON exact, HTTPS, taille bornée ; réponses sans cache. Aucune session navigateur."""
    def out(status, value):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'no-store'), ('Pragma', 'no-cache')]}
    route = path[len(PREFIXE_ROUTE):] if path.startswith(PREFIXE_ROUTE) else ''
    if route not in ROUTES or env.get('REQUEST_METHOD') != 'POST':
        return out('404 Not Found', {'error': 'introuvable'})
    if getattr(origin, 'scheme', '') != 'https' or (env.get('HTTP_X_FORWARDED_PROTO') != 'https' and env.get('wsgi.url_scheme') != 'https'):
        return out('403 Forbidden', {'error': 'https_obligatoire'})
    try:
        longueur = int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:
        longueur = -1
    limite = CORPS_MAX
    if route == 'ia_demande':   # 5.6.121 (lot P12, PL6) : une rédaction confiée au serveur porte ses messages
        from .moteur_serveur56121 import CORPS_MAX as limite
    if longueur < 0 or longueur > limite:
        return out('413 Payload Too Large', {'error': 'requete_trop_longue'})
    if str(env.get('CONTENT_TYPE') or '').split(';')[0].strip() != 'application/json':
        return out('415 Unsupported Media Type', {'error': 'json_requis'})
    brut = env['wsgi.input'].read(longueur) if longueur else b''
    try:
        data = json.loads(brut.decode('utf-8') or '{}')
    except (ValueError, UnicodeError):
        data = None
    if not isinstance(data, dict):
        return out('400 Bad Request', {'error': 'json_invalide'})
    from .garde5670 import client_ip
    ip = client_ip(env)
    try:
        ensure_schema(desk)
        if route == 'identite':
            return out('200 OK', identite_serveur(desk))
        if route == 'associer':
            if _trop_d_echecs(ip):
                raise Stop('trop_de_tentatives')
            try:
                return out('200 OK', associer_par_code(desk, data))
            except Stop:
                _trop_d_echecs(ip, noter=True)
                raise
        poste, corps = verifier_enveloppe(desk, route, data)
        if route == 'battement':
            return out('200 OK', battement(desk, poste, corps))
        if route == 'controle':
            return out('200 OK', controle(desk, poste, corps))
        if route == 'connexion_recue':   # 5.6.120 (lot S3)
            from .transfert_poste56120 import recevoir
            return out('200 OK', recevoir(desk, poste, corps))
        if route in ('ia_etat', 'ia_demande', 'ia_resultat'):   # 5.6.121 (lot P12, PL6)
            from .moteur_serveur56121 import route_signee
            return out('200 OK', route_signee(desk, route, poste, corps))
        return out('200 OK', deposer_recu(desk, poste, corps))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out(STATUTS.get(code, '400 Bad Request'), {'error': code})


# ======================================================================================== poste : lien avec le serveur et tirage
def _transport_https(url, corps, timeout=20):
    """POST JSON vers le serveur du cabinet (HTTPS vérifié), présenté à la passerelle des sorties ; rend (statut, objet)."""
    import urllib.error
    import urllib.request
    from .passerelle5689 import presenter
    presenter('POST', url, corps)
    req = urllib.request.Request(url, data=corps, method='POST', headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return r.status, json.loads(r.read(CORPS_MAX * 4).decode('utf-8') or '{}')
    except urllib.error.HTTPError as ex:
        try:
            return ex.code, json.loads(ex.read(CORPS_MAX).decode('utf-8') or '{}')
        except (ValueError, UnicodeError):
            return ex.code, {'error': 'reponse_invalide'}
    except (OSError, ValueError):
        return 0, {'error': 'serveur_injoignable'}


TRANSPORT = {'fn': _transport_https}


def _appeler(url_base, route, objet, transport=None):
    corps = json.dumps(objet, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    statut, reponse = (transport or TRANSPORT['fn'])(url_base.rstrip('/') + PREFIXE_ROUTE + route, corps)
    return int(statut or 0), reponse if isinstance(reponse, dict) else {}


def _url_serveur(url):
    url = str(url or '').strip().rstrip('/')
    try:
        p = urllib.parse.urlsplit(url)
        hote = p.hostname or ''
    except ValueError:
        raise Stop('adresse_serveur_invalide') from None
    if p.scheme != 'https' or not hote or p.username is not None or p.password is not None or p.query or p.fragment or len(url) > 300:
        raise Stop('adresse_serveur_invalide')
    return url


def lien(desk):
    if not _presentes(desk):
        return None
    return _row(desk, 'SELECT * FROM delegation56118_lien WHERE id=1')


def relier(desk, acteur, url, code, empreinte_serveur='', transport=None):
    """Poste : relie CE poste au serveur du cabinet avec le code court affiché par le serveur. Rend l'empreinte du poste, à approuver
    dans la session du serveur. L'empreinte du serveur (si saisie) doit correspondre à celle que le serveur annonce."""
    P = _P()
    from .liaison56103 import empreinte, empreinte_lisible
    if acteur[1] not in ('administrateur', 'avocat', 'assistant'):
        raise Stop('role_insuffisant')
    url = _url_serveur(url)
    ensure_schema(desk)
    statut, ident = _appeler(url, 'identite', {}, transport)
    if statut != 200 or not ident.get('serveur') or not ident.get('cle_serveur'):
        raise Stop('serveur_injoignable')
    try:
        calculee = empreinte(P._d64(ident['cle_serveur']))
    except (ValueError, TypeError):
        raise Stop('serveur_injoignable') from None
    if calculee != ident['serveur']:
        raise Stop('empreinte_serveur_differente')
    vue = str(empreinte_serveur or '').replace(' ', '').upper()
    if vue and empreinte_lisible(ident['serveur']).replace(' ', '') != vue:
        raise Stop('empreinte_serveur_differente')
    demande = P.demande_poste(desk.c['state_dir'], str(code or '').strip(), ident['serveur'])
    statut, rep = _appeler(url, 'associer', {'code': str(code or '').strip(), 'demande': demande}, transport)
    if statut != 200:
        raise Stop(str(rep.get('error') or 'serveur_injoignable'))
    if rep.get('serveur') != ident['serveur']:
        raise Stop('empreinte_serveur_differente')
    quand = P._iso()
    desk.db.execute('INSERT INTO delegation56118_lien(id,serveur_url,serveur_id,cle_serveur,poste,etat,sequence,cree_le,maj_le) VALUES(1,?,?,?,?,?,0,?,?) '
                    'ON CONFLICT(id) DO UPDATE SET serveur_url=excluded.serveur_url, serveur_id=excluded.serveur_id, cle_serveur=excluded.cle_serveur, '
                    "poste=excluded.poste, etat=excluded.etat, vue='[]', motif='', maj_le=excluded.maj_le",
                    (url, ident['serveur'], ident['cle_serveur'], demande['poste'], 'a_approuver', quand, quand))
    desk.db.commit()
    desk.audit('delegation56118_relie', {'serveur': ident['serveur'][:8], 'par': str(acteur[0])[:120]})
    return {'etat': 'a_approuver', 'empreinte_poste': empreinte_lisible(demande['poste']), 'empreinte_serveur': empreinte_lisible(ident['serveur'])}


def delier(desk, acteur):
    """Poste : ne plus tirer d'ordres du serveur (le lien est marqué délié ; les autorisations déléguées encore actives sont révoquées)."""
    if acteur[1] not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')
    li = lien(desk)
    if li:
        desk.db.execute("UPDATE delegation56118_lien SET etat='delie', maj_le=? WHERE id=1", (_P()._iso(),))
        desk.db.commit()
        _revoquer_locales(desk, 'poste_delie')
    return {'etat': 'delie'}


def _enveloppe(desk, li, route, corps):
    P = _P()
    sequence = max(int(li['sequence'] or 0) + 1, int(time.time() * 1000))
    desk.db.execute('UPDATE delegation56118_lien SET sequence=? WHERE id=1', (sequence,))
    desk.db.commit()
    li['sequence'] = sequence
    env = {'route': route, 'poste': li['poste'], 'sequence': sequence, 'le': P._iso(), 'corps': corps}
    P._sans_secret(env)
    ident = P._identite(desk.c['state_dir'])
    return {'enveloppe': env, 'signature': P._b64(ident.signer(P._canon(env)))}


def _signe(desk, li, route, corps, transport=None):
    statut, rep = _appeler(li['serveur_url'], route, _enveloppe(desk, li, route, corps), transport)
    code = str(rep.get('error') or '')
    if statut == 403 and code in MOTIFS_POSTE:
        etat = {'poste_revoque': 'revoque', 'poste_inconnu': 'revoque', 'poste_non_approuve': 'a_approuver'}[code]
        desk.db.execute('UPDATE delegation56118_lien SET etat=?, motif=?, maj_le=? WHERE id=1', (etat, code, _P()._iso()))
        desk.db.commit()
        if etat == 'revoque':
            _revoquer_locales(desk, code)        # poste révoqué : le prochain effet est arrêté
    return statut, rep


def _revoquer_locales(desk, motif):
    """Autorisations locales des étapes déléguées encore actives : révoquées (le navigateur supervisé s'arrête au pas suivant)."""
    P = _P()
    for r in _rows(desk, "SELECT nonce, autorisation, etat FROM delegation56118_a_executer WHERE etat IN ('a_consentir','pret','en_cours')"):
        if r['autorisation']:
            desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1, maj_le=? WHERE id=? AND etat!='revoquee'",
                            (P._iso(), r['autorisation']))
        nouvel = 'a_rapprocher' if r['etat'] == 'en_cours' else 'refuse'
        desk.db.execute('UPDATE delegation56118_a_executer SET etat=?, motif=?, maj_le=? WHERE nonce=?', (nouvel, motif, P._iso(), r['nonce']))
        _preparer_recu(desk, r['nonce'], nouvel, {'motif': motif})
    desk.db.commit()


def _preparer_recu(desk, nonce, etat, resume):
    P = _P()
    r = _row(desk, 'SELECT * FROM delegation56118_a_executer WHERE nonce=?', (nonce,))
    if not r or r['recu']:
        return
    ordre = _json(r['ordre'], {})
    try:
        recu = P.recu_poste(desk, ordre, etat, resume)
    except Stop:
        return
    desk.db.execute('UPDATE delegation56118_a_executer SET recu=?, maj_le=? WHERE nonce=?', (json.dumps(recu, ensure_ascii=False), P._iso(), nonce))
    desk.db.commit()


def _cle_consentement(li, ordre):
    consigne = ordre.get('consigne') or {}
    if consigne.get('accord'):
        return 'accord:%s:%s' % (li['serveur_id'][:16], consigne['accord'])
    if ordre.get('mission'):
        return 'mission:%s:%s' % (li['serveur_id'][:16], ordre['mission'])
    return 'etape:%s:%s' % (li['serveur_id'][:16], ordre['operation'])


def _recevoir_ordre(desk, li, envoi):
    """Ordre signé reçu : vérifié (clé du serveur enregistrée), inscrit ; consentement déjà donné pour cet accord ou cette mission → prêt."""
    P = _P()
    ordre = envoi.get('ordre') if isinstance(envoi, dict) else None
    if not isinstance(ordre, dict) or _row(desk, 'SELECT 1 x FROM delegation56118_a_executer WHERE nonce=?', (str(ordre.get('nonce') or ''),)):
        return None
    try:
        ordre = P.verifier_ordre(desk, envoi, li['cle_serveur'])
    except Stop as ex:
        desk.db.execute('UPDATE delegation56118_lien SET motif=?, maj_le=? WHERE id=1', (str(ex).split(':')[0][:60], P._iso()))
        desk.db.commit()
        return None
    consigne = ordre.get('consigne') or {}
    deja = _row(desk, 'SELECT par, role FROM delegation56118_consentements WHERE cle=?', (_cle_consentement(li, ordre),))
    quand = P._iso()
    desk.db.execute('INSERT INTO delegation56118_a_executer(nonce,operation,mission,accord,tache,site,domaines,expire,ordre,etat,par,role,cree_le,maj_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ordre['nonce'], ordre['operation'], ordre.get('mission') or '', str(consigne.get('accord') or ''), _texte(consigne.get('tache'), MAX_TACHE),
                     _hote(consigne.get('site')), json.dumps(ordre.get('domaines') or []), ordre['expire'], json.dumps(ordre, ensure_ascii=False),
                     'pret' if deja else 'a_consentir', deja['par'] if deja else '', deja['role'] if deja else '', quand, quand))
    desk.db.commit()
    return ordre['nonce']


def consentir(desk, acteur, nonce, accepter):
    """Poste : la personne accepte (ou refuse) l'étape demandée par le serveur. Accepter vaut pour cet accord de mission (ou cette mission)."""
    P = _P()
    ensure_schema(desk)
    compte, role = acteur
    if role not in ('administrateur', 'avocat', 'assistant'):
        raise Stop('role_insuffisant')
    r = _row(desk, "SELECT * FROM delegation56118_a_executer WHERE nonce=? AND etat='a_consentir'", (str(nonce or '')[:64],))
    li = lien(desk)
    if not r or not li:
        raise Stop('ordre_introuvable')
    quand = P._iso()
    if accepter:
        ordre = _json(r['ordre'], {})
        desk.db.execute('INSERT OR REPLACE INTO delegation56118_consentements(cle,serveur,mission,accord,par,role,le) VALUES(?,?,?,?,?,?,?)',
                        (_cle_consentement(li, ordre), li['serveur_id'], r['mission'], r['accord'], compte, role, quand))
        desk.db.execute("UPDATE delegation56118_a_executer SET etat='pret', par=?, role=?, maj_le=? WHERE nonce=?", (compte, role, quand, r['nonce']))
        desk.db.commit()
        desk.audit('delegation56118_consentement', {'operation': r['operation'][:24], 'par': str(compte)[:120]})
        _reveiller()
        return {'etat': 'pret', 'message': MESSAGES['consentement_donne']}
    desk.db.execute("UPDATE delegation56118_a_executer SET etat='refuse', par=?, role=?, motif='refus_de_la_personne', maj_le=? WHERE nonce=?",
                    (compte, role, quand, r['nonce']))
    desk.db.commit()
    _preparer_recu(desk, r['nonce'], 'refuse', {'motif': 'refus_de_la_personne'})
    _reveiller()
    return {'etat': 'refuse', 'message': MESSAGES['consentement_refuse']}


def _autorisation_locale(desk, r):
    """Autorisation de CE poste bornée à l'ordre : sites exacts et échéance de l'ordre, au nom de la personne qui a consenti. Elle est
    relue à chaque pas du navigateur supervisé (``navigateur5673._accord``) ; sa révocation l'arrête au pas suivant."""
    P = _P()
    ident, quand = 'dlg-' + secrets.token_hex(12), P._iso()
    desk.db.execute('INSERT INTO poste56109_autorisations(id,mission,utilisateur,role,cabinet,poste,revision,etat,expire,sources,sorties,domaines,connecteurs,'
                    'reseau_interdit,limite_etapes,etapes,catalogue,cle,cree_le,maj_le,nature,phrase,operations) '
                    "VALUES(?,?,?,?,?,?,1,'active',?,'[]','[]',?,'[]',0,40,0,'{}',?,?,?,?,?,?)",
                    (ident, 'delegation:' + r['operation'][:56], r['par'], r['role'] or 'avocat', P._cabinet(desk), P.identite_poste(desk), r['expire'],
                     r['domaines'], 'dlg-' + r['nonce'][:40], quand, quand, 'mission56118', 'Étape confiée par le serveur du cabinet', json.dumps(['navigateur'])))
    desk.db.commit()
    return ident


class ExecuteurNavigateur:
    """Exécuteur réel du poste : navigateur supervisé (``navigateur5673``), sous l'autorisation locale de l'ordre."""

    def lancer(self, desk, entree, acteur, autorisation):
        from . import navigateur5673 as nv
        tache = entree['tache'] if not entree['site'] else 'Sur le site %s : %s' % (entree['site'], entree['tache'])
        return nv.manager(desk.c).start(acteur[0], tache, _dossier_local(desk, entree), role=acteur[1], autorisation=autorisation)['id']

    def fichiers(self, desk, seance):
        """5.6.118 (lot O, cas 3) : chemins des fichiers rangés par la séance (pages enregistrées, téléchargements) — chemins seulement,
        jamais leur contenu ; ils voyagent dans le reçu pour que le serveur relise lui-même le récapitulatif dans le dossier."""
        from . import navigateur5673 as nv
        for h in nv.history(desk, 50):
            if h['id'] == seance:
                return [str(f.get('chemin') or '') for f in h.get('fichiers') or [] if isinstance(f, dict) and str(f.get('chemin') or '').startswith('/')][:10]
        return []


def _dossier_local(desk, entree):
    """5.6.118 (lot O, cas 3) : dossier de l'ordre (consigne) s'il existe aussi sur ce poste : la séance y range ses pages enregistrées ; sinon
    aucun dossier (rangement sur le poste, comportement antérieur)."""
    try:
        dossier = str((_json(entree.get('ordre'), {}).get('consigne') or {}).get('dossier') or '')
        if not dossier:
            return ''
        from .common import load_matters
        return dossier if any(str(m['id']) == dossier for m in load_matters(desk.c)) else ''
    except Exception:   # noqa: BLE001 — liste des dossiers illisible : aucun dossier
        return ''

    def etat(self, desk, seance):
        from . import navigateur5673 as nv
        s = nv.manager(desk.c).session
        if s is not None and s.id == seance:
            return s.state
        for h in nv.history(desk, 50):
            if h['id'] == seance:
                return h['etat'] if h['etat'] in nv.FINALS else 'erreur'      # séance interrompue (application relancée) : jamais « terminée »
        return 'erreur'


EXECUTEUR = {'objet': None}
FINALS = ('termine', 'arrete', 'erreur', 'limite_atteinte', 'a_verifier')


def _executer_prets(desk, li, executeur, transport=None):
    P = _P()
    for r in _rows(desk, "SELECT * FROM delegation56118_a_executer WHERE etat='pret' ORDER BY cree_le"):
        if P._ts(r['expire']) <= P._maintenant().timestamp():
            desk.db.execute("UPDATE delegation56118_a_executer SET etat='refuse', motif='ordre_expire', maj_le=? WHERE nonce=?", (P._iso(), r['nonce']))
            desk.db.commit()
            _preparer_recu(desk, r['nonce'], 'refuse', {'motif': 'ordre_expire'})
            continue
        statut, rep = _signe(desk, li, 'controle', {'nonce': r['nonce']}, transport)
        if statut != 200:
            return                                   # serveur muet ou poste refusé : rien n'est lancé
        if not rep.get('valide'):
            motif = str(rep.get('motif') or 'etape_annulee')[:60]
            desk.db.execute("UPDATE delegation56118_a_executer SET etat='refuse', motif=?, maj_le=? WHERE nonce=?", (motif, P._iso(), r['nonce']))
            desk.db.commit()
            _preparer_recu(desk, r['nonce'], 'refuse', {'motif': motif})
            continue
        autorisation = r['autorisation'] or _autorisation_locale(desk, r)
        try:
            seance = executeur.lancer(desk, r, (r['par'], r['role'] or 'avocat'), autorisation)
        except Stop as ex:
            code = str(ex).split(':')[0]
            if code in ('une_seance_est_deja_en_cours', 'fenetre_normale_ouverte'):
                desk.db.execute('UPDATE delegation56118_a_executer SET autorisation=?, motif=?, maj_le=? WHERE nonce=?', (autorisation, code, P._iso(), r['nonce']))
                desk.db.commit()
                return                               # le navigateur est occupé : nouvel essai au prochain tirage (rien n'est parti)
            desk.db.execute("UPDATE delegation56118_a_executer SET etat='refuse', autorisation=?, motif=?, maj_le=? WHERE nonce=?",
                            (autorisation, code[:60], P._iso(), r['nonce']))
            desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1, maj_le=? WHERE id=?", (P._iso(), autorisation))
            desk.db.commit()
            _preparer_recu(desk, r['nonce'], 'refuse', {'motif': code[:60]})
            continue
        desk.db.execute("UPDATE delegation56118_a_executer SET etat='en_cours', autorisation=?, seance=?, motif='', maj_le=? WHERE nonce=?",
                        (autorisation, str(seance)[:64], P._iso(), r['nonce']))
        desk.db.commit()
        return                                       # une séance à la fois sur le poste


def _suivre_en_cours(desk, li, executeur, transport=None):
    P = _P()
    for r in _rows(desk, "SELECT * FROM delegation56118_a_executer WHERE etat='en_cours'"):
        etat = executeur.etat(desk, r['seance'])
        if etat not in FINALS:
            statut, rep = _signe(desk, li, 'controle', {'nonce': r['nonce']}, transport)
            if statut == 200 and not rep.get('valide'):     # accord révoqué ou étape annulée : le prochain effet est arrêté
                desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1, maj_le=? WHERE id=? AND etat!='revoquee'",
                                (P._iso(), r['autorisation']))
                desk.db.commit()
            continue
        final = 'confirme' if etat == 'termine' else 'a_rapprocher'
        desk.db.execute('UPDATE delegation56118_a_executer SET etat=?, motif=?, maj_le=? WHERE nonce=?', (final, '' if final == 'confirme' else etat, P._iso(), r['nonce']))
        desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1, maj_le=? WHERE id=? AND etat!='revoquee'",
                        (P._iso(), r['autorisation']))
        desk.db.commit()
        resume = {'seance_etat': etat} if final == 'confirme' else {'seance_etat': etat, 'motif': etat}
        lire = getattr(executeur, 'fichiers', None)
        if final == 'confirme' and lire is not None:   # 5.6.118 (lot O, cas 3) : chemins des pages enregistrées (récapitulatif), sans contenu
            try:
                chemins = [str(x)[:300] for x in (lire(desk, r['seance']) or []) if str(x).startswith('/')][:10]
            except Exception:   # noqa: BLE001 — historique illisible : le reçu part sans chemins
                chemins = []
            if chemins:
                resume['fichiers'] = chemins
        _preparer_recu(desk, r['nonce'], final, resume)


def _annuler_locales(desk, nonces):
    P = _P()
    for nonce in nonces:
        r = _row(desk, 'SELECT * FROM delegation56118_a_executer WHERE nonce=?', (str(nonce)[:64],))
        if not r or r['etat'] not in ('a_consentir', 'pret', 'en_cours'):
            continue
        if r['autorisation']:
            desk.db.execute("UPDATE poste56109_autorisations SET etat='revoquee', revision=revision+1, maj_le=? WHERE id=? AND etat!='revoquee'",
                            (P._iso(), r['autorisation']))
        nouvel = 'a_rapprocher' if r['etat'] == 'en_cours' else 'refuse'
        desk.db.execute('UPDATE delegation56118_a_executer SET etat=?, motif=?, maj_le=? WHERE nonce=?', (nouvel, 'annulee_par_le_serveur', P._iso(), r['nonce']))
        desk.db.commit()
        _preparer_recu(desk, r['nonce'], nouvel, {'motif': 'annulee_par_le_serveur'})


def _envoyer_recus(desk, li, transport=None):
    for r in _rows(desk, "SELECT nonce, recu FROM delegation56118_a_executer WHERE recu<>'' AND recu_envoye=0"):
        statut, rep = _signe(desk, li, 'recu', {'envoi': _json(r['recu'], {})}, transport)
        if statut == 200 or str(rep.get('error') or '') in ('recu_deja_enregistre', 'recu_invalide', 'bail_perime'):
            desk.db.execute('UPDATE delegation56118_a_executer SET recu_envoye=1, maj_le=? WHERE nonce=?', (_P()._iso(), r['nonce']))
            desk.db.commit()


def tirer(desk, transport=None, executeur=None):
    """Poste : un cycle du compagnon — battement signé, ordres reçus, annulations, exécution des étapes acceptées, reçus. Sans lien : rien."""
    P = _P()
    li = lien(desk)
    if not li or li['etat'] in ('delie', 'revoque'):
        return {'etat': li['etat'] if li else 'non_relie'}
    executeur = executeur or EXECUTEUR['objet'] or ExecuteurNavigateur()
    etats = {r['nonce']: r['etat'] for r in _rows(desk, "SELECT nonce, etat FROM delegation56118_a_executer WHERE etat IN ('a_consentir','pret','en_cours')")}
    statut, rep = _signe(desk, li, 'battement', {'etats': etats, 'version': VERSION}, transport)
    if statut != 200:
        li = lien(desk)
        return {'etat': li['etat'], 'motif': str(rep.get('error') or 'serveur_injoignable')}
    desk.db.execute("UPDATE delegation56118_lien SET etat='associe', vue=?, dernier_contact=?, motif='', maj_le=? WHERE id=1",
                    (json.dumps(rep.get('etapes') or [], ensure_ascii=False)[:20000], P._iso(), P._iso()))
    desk.db.commit()
    li = lien(desk)
    recus = [n for n in (_recevoir_ordre(desk, li, e) for e in (rep.get('ordres') or [])[:10]) if n]
    _annuler_locales(desk, rep.get('annulations') or [])
    _suivre_en_cours(desk, li, executeur, transport)
    _executer_prets(desk, li, executeur, transport)
    _envoyer_recus(desk, li, transport)
    try:   # 5.6.120 (lot S3) : demandes de connexion du serveur (signature du serveur vérifiée) et boîtes chiffrées encore à remettre
        from .transfert_poste56120 import recevoir_demandes, renvoyer
        recevoir_demandes(desk, li, rep.get('connexions') or [])
        renvoyer(desk, transport)
    except Exception:   # noqa: BLE001 — le cycle du compagnon continue
        pass
    return {'etat': 'associe', 'ordres': recus}


def vue_poste(desk):
    """Poste : lien avec le serveur, étapes à accepter, étapes en cours et état des étapes vu par le serveur (sans secret)."""
    from .liaison56103 import empreinte_lisible
    li = lien(desk)
    if not li:
        return {'relie': False}
    a = _rows(desk, 'SELECT nonce, operation, tache, site, etat, motif, maj_le FROM delegation56118_a_executer ORDER BY cree_le DESC LIMIT 10')
    return {'relie': True, 'etat': li['etat'], 'serveur': li['serveur_url'], 'empreinte_serveur': empreinte_lisible(li['serveur_id']),
            'empreinte_poste': empreinte_lisible(li['poste']), 'dernier_contact': li['dernier_contact'], 'motif': li['motif'],
            'a_consentir': [x for x in a if x['etat'] == 'a_consentir'], 'recents': [x for x in a if x['etat'] != 'a_consentir'],
            'vue': _json(li['vue'], [])}


# ======================================================================================== fil du compagnon (service web du poste)
_FIL = {'fil': None, 'reveil': None, 'arret': None}


def _reveiller():
    if _FIL['reveil'] is not None:
        _FIL['reveil'].set()


def demarrer_compagnon(config_path, auth_path, intervalle=INTERVALLE_TIRAGE):
    """Fil du SERVICE web du poste (``web.serve``), jamais sur le serveur ni dans l'ExApp : tire les ordres du serveur relié."""
    from .common import load_config
    from .desk import Desk
    try:
        auth = json.loads(open(auth_path, encoding='utf-8').read())
    except (OSError, ValueError):
        auth = {}
    cfg = load_config(config_path)
    if not _P()._poste_local(auth, cfg) or (_FIL['fil'] is not None and _FIL['fil'].is_alive()):
        return None
    reveil, arret = threading.Event(), threading.Event()
    _FIL.update(reveil=reveil, arret=arret)

    def boucle():
        desk = None
        while not arret.is_set():
            try:
                if desk is None:
                    desk = Desk(cfg)              # une base ouverte pour la vie du fil (rouverte après une erreur)
                tirer(desk)
            except Exception:   # noqa: BLE001 — le compagnon ne s'arrête jamais sur une erreur
                try:
                    if desk is not None:
                        desk.db.close()
                except Exception:   # noqa: BLE001
                    pass
                desk = None
            reveil.wait(intervalle)
            reveil.clear()
    _FIL['fil'] = threading.Thread(target=boucle, name='delegation56118-compagnon', daemon=True)
    _FIL['fil'].start()
    return _FIL['fil']


# ======================================================================================== affichage (texte construit ici, échappé)
def _date(iso):
    return str(iso or '')[:16].replace('T', ' ')


def section_html(desk, acteur, local):
    """Bloc ajouté à « Accès à ce poste » : sur le poste, lien avec le serveur et étapes à accepter ; sur le serveur, postes et étapes."""
    from html import escape as e
    if local:
        v = vue_poste(desk)
        if not v['relie'] or v['etat'] == 'delie':
            return ('<div class="n56118-delegation" data-dlg56118-poste><h3>Étapes confiées par le serveur du cabinet</h3>'
                    '<p class="ax-muted">Reliez ce poste au serveur du cabinet : le serveur lui confie alors les étapes du navigateur supervisé, '
                    'avec votre accord sur ce poste.</p><form class="n56118-relier" data-dlg56118-api="m56109/poste/relier">'
                    '<label>Adresse du serveur (https)<input name="url" type="url" required placeholder="https://"></label>'
                    '<label>Code affiché par le serveur<input name="code" required inputmode="numeric" autocomplete="off"></label>'
                    '<label>Empreinte du serveur (facultatif)<input name="empreinte" autocomplete="off"></label>'
                    '<button class="ax-btn" type="submit">Relier ce poste</button><p class="n56118-statut" role="status"></p></form></div>')
        etats = {'a_approuver': 'Relié : empreinte à approuver dans la session du serveur', 'associe': 'Relié au serveur du cabinet',
                 'revoque': 'Ce poste a été révoqué par le serveur : il ne reçoit plus rien'}
        lignes = ''.join('<li data-etat="%s"><span>%s</span> · <strong>%s</strong>%s</li>' % (
            e(x['etat'], quote=True), e(x['tache'][:120]), e(ETATS_LOCAUX.get(x['etat'], x['etat'])), (' · <span>%s</span>' % e(x['motif'])) if x['motif'] else '')
            for x in v['recents'])
        demandes = ''.join(('<li class="n56118-demande"><p><strong>Le serveur demande :</strong> <span>%s</span>%s</p>'
                            '<button class="ax-btn" type="button" data-dlg56118-api="m56109/poste/consentir" data-nonce="%s" data-accepter="1">Accepter sur ce poste</button> '
                            '<button class="ax-btn ghost" type="button" data-dlg56118-api="m56109/poste/consentir" data-nonce="%s" data-accepter="0">Refuser</button></li>') % (
            e(x['tache'][:300]), (' <span class="ax-muted">(%s)</span>' % e(x['site'])) if x['site'] else '', e(x['nonce'], quote=True), e(x['nonce'], quote=True))
            for x in v['a_consentir'])
        autres = ''.join('<li><span>%s</span> · <strong>%s</strong>%s</li>' % (e(x.get('tache', '')), e(x.get('libelle', '')),
                                                                             (' · <span>%s</span>' % e(x['precision'])) if x.get('precision') else '')
                         for x in v['vue'][:10] if isinstance(x, dict))
        return ('<div class="n56118-delegation" data-dlg56118-poste><h3>Étapes confiées par le serveur du cabinet</h3>'
                '<p class="n56118-lien" role="status"><strong>%s</strong> · <span>%s</span></p>'
                '<p class="ax-muted"><span>Empreinte de ce poste :</span> <code>%s</code> · <span>Empreinte du serveur :</span> <code>%s</code></p>'
                '%s%s%s<p><button class="ax-btn ghost" type="button" data-dlg56118-api="m56109/poste/delier">Délier ce poste</button></p>'
                '<p class="n56118-statut" role="status"></p></div>') % (
            e(etats.get(v['etat'], v['etat'])), e(v['serveur']), e(v['empreinte_poste']), e(v['empreinte_serveur']),
            ('<ul class="n56118-demandes">%s</ul>' % demandes) if demandes else '',
            ('<h4>Étapes exécutées sur ce poste</h4><ul class="n56118-liste">%s</ul>' % lignes) if lignes else '',
            ('<h4>Étapes du cabinet vues par le serveur</h4><ul class="n56118-liste">%s</ul>' % autres) if autres else '')
    etat = etat_serveur(desk, acteur)
    lignes_postes = ''.join(('<li data-joignable="%s"><strong>%s</strong> · <span>%s</span>%s</li>') % (
        '1' if p['joignable'] else '0', e(p['libelle']),
        e('Connecté' if p['joignable'] else ('Empreinte à approuver' if p['etat'] == 'a_approuver' else 'Hors ligne')),
        (' <button class="ax-btn ghost" type="button" data-dlg56118-api="m56109/poste/revoquer-poste" data-poste="%s">Révoquer</button>' % e(p['court'], quote=True))
        if p['etat'] == 'associe' else
        (' <form class="n56118-approuver" data-dlg56118-api="m56109/poste/approuver"><input type="hidden" name="poste" value="%s">'
         '<label>Empreinte affichée par le poste<input name="empreinte" required autocomplete="off"></label>'
         '<button class="ax-btn" type="submit">Approuver</button></form>' % e(p['court'], quote=True)))
        for p in etat['postes'])
    return ('<div class="n56118-delegation" data-dlg56118-serveur><h3>Postes qui exécutent les étapes du navigateur</h3>'
            '<p class="ax-muted">Le serveur n’a ni navigateur, ni certificats, ni le disque de l’avocat : une étape du navigateur supervisé est '
            'confiée à un poste appairé, avec l’accord de la personne sur ce poste. Sans poste connecté, l’étape attend.</p>'
            '%s<p><button class="ax-btn" type="button" data-dlg56118-api="m56109/poste/appairer">Appairer un poste</button></p>'
            '<p class="n56118-statut" role="status"></p>%s</div>') % (
        ('<ul class="n56118-postes">%s</ul>' % lignes_postes) if lignes_postes else '<p>Aucun poste appairé.</p>', liste_etapes_html(etat['etapes']))


ETATS_LOCAUX = {'a_consentir': 'À accepter', 'pret': 'Acceptée', 'en_cours': 'En cours', 'confirme': 'Reçu : confirmé', 'refuse': 'Reçu : refusé',
                'a_rapprocher': 'Reçu : à rapprocher'}


def liste_etapes_html(liste):
    from html import escape as e
    if not liste:
        return ''
    items = []
    for x in liste:
        actions = ''
        if 'annuler' in x['actions']:
            actions += (' <button class="ax-btn ghost" type="button" data-dlg56118-api="m56109/poste/annuler-etape" data-id="%s">Annuler</button>'
                        % e(x['id'], quote=True))
        items.append('<li data-etat="%s"><strong>%s</strong>%s · <span>%s</span>%s%s</li>' % (
            e(x['etat'], quote=True), e(x['libelle']), (' · <span>%s</span>' % e(x['precision'])) if x['precision'] else '', e(x['tache']),
            (' <span class="ax-muted">(%s)</span>' % e(x['site'])) if x['site'] else '', actions))
    return '<h4>Étapes confiées</h4><ul class="n56118-liste" data-dlg56118-etapes>%s</ul>' % ''.join(items)

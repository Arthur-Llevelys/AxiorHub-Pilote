"""5.6.120 (lot S3) : connexion Microsoft du SERVEUR faite sur un POSTE associé, puis transmise chiffrée au serveur.

Pourquoi : le code d'appareil (seule voie d'un serveur sans navigateur) est déconseillé par Microsoft et bloqué par une politique gérée dans
beaucoup de locataires. Le poste, lui, sait faire la connexion par le navigateur avec retour ``http://localhost`` (PKCE).

Canal : celui du compagnon (``delegation56118`` : poste associé par code et empreinte, enveloppes signées par la clé Ed25519 du poste,
séquence croissante, HTTPS). Le poste tire, le serveur ne se connecte jamais au poste. Identités : celles de ``liaison56103`` (aucun
troisième système).

Déroulé :
1. **Serveur** (administrateur, ou la personne pour son propre compte) : « Se connecter depuis un poste associé » → demande
   (``transfert56120_demandes``) liée au compte, aux capacités, à l'identifiant client ; aucune portée interdite (``microsoft56103.portees``).
2. **Battement** du poste : le serveur rend ses demandes en attente, chacune SIGNÉE par la clé Ed25519 du serveur et portant sa clé
   d'échange X25519 ; le poste vérifie la signature avec la clé du serveur enregistrée à l'association (jamais celle jointe), puis
   l'inscrit « à consentir ».
3. **Poste** : la personne clique « Se connecter avec Microsoft pour le serveur » ; la page Microsoft s'ouvre (PKCE S256, état à usage
   unique, retour sur une écoute ponctuelle de 127.0.0.1) ; le code est échangé SUR LE POSTE ; le jeton de renouvellement est aussitôt
   chiffré pour le serveur (X25519 éphémère × X25519 du serveur, HKDF-SHA256, ChaCha20-Poly1305, données associées = demande ‖ « connexion »
   ‖ serveur : ``liaison56103.chiffrer_secret``) ; seul le chiffré est gardé (le temps de l'envoi) ; rien n'est conservé en clair sur le
   poste, ni jeton d'accès, ni jeton de renouvellement.
4. **Route signée** ``connexion_recue`` : le serveur déchiffre avec SA clé, échange le jeton de renouvellement chez Microsoft (même client
   public), contrôle les portées (aucune interdite) et l'identité, puis enregistre la connexion comme les autres (``microsoft56103._finaliser``,
   tentative courante, génération). Une demande ne sert qu'une fois ; expirée (30 minutes) ou annulée, elle n'active rien.
5. **Secours** : le code d'appareil de ``microsoft56103`` reste proposé (« si aucun poste n'est associé »).

Aucun jeton, code, vérificateur ni secret dans une enveloppe en clair, la base, le journal ou une réponse : seule la boîte chiffrée passe.
"""
import base64
import json
import re
import secrets
import time
import uuid

from .common import Stop

DUREE = 30 * 60                     # secondes : validité d'une demande (le consentement sur le poste peut prendre du temps)
NOM = 'connexion'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS transfert56120_demandes(id TEXT PRIMARY KEY, compte TEXT NOT NULL, capacites TEXT NOT NULL, client TEXT NOT NULL,
  etat TEXT NOT NULL, poste TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', expire REAL NOT NULL, cree TEXT NOT NULL, maj TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS transfert56120_demandes_compte ON transfert56120_demandes(compte, etat);
CREATE TABLE IF NOT EXISTS transfert56120_poste(id TEXT PRIMARY KEY, serveur TEXT NOT NULL, compte TEXT NOT NULL, capacites TEXT NOT NULL,
  client TEXT NOT NULL, cle_echange TEXT NOT NULL, expire REAL NOT NULL, etat TEXT NOT NULL, etat_hash TEXT NOT NULL DEFAULT '',
  verificateur TEXT NOT NULL DEFAULT '', redirect TEXT NOT NULL DEFAULT '', boite TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '',
  cree TEXT NOT NULL, maj TEXT NOT NULL);
'''
ETATS = {'attente': 'En attente d’un poste associé', 'livree': 'Transmise au poste : connexion à faire sur le poste', 'active': 'Connexion reçue et active',
         'refusee': 'Refusée', 'expiree': 'Expirée', 'annulee': 'Annulée'}
ETATS_POSTE = {'a_consentir': 'Demande du serveur : à accepter', 'en_cours': 'Page Microsoft ouverte', 'a_envoyer': 'Connexion chiffrée, envoi en cours',
               'envoyee': 'Connexion transmise au serveur', 'refusee': 'Refusée', 'expiree': 'Expirée'}
MESSAGES = {
    'transfert56120_aucun_poste': 'Aucun poste associé à votre compte : associez un poste (Paramètres › Postes), ou utilisez le code d’appareil en secours.',
    'transfert56120_demande_inconnue': 'Demande de connexion inconnue, déjà utilisée ou expirée.',
    'transfert56120_signature_serveur': 'Demande refusée : elle n’est pas signée par le serveur associé à ce poste.',
    'transfert56120_indechiffrable': 'Connexion reçue mais illisible : recommencez depuis le poste.',
    'transfert56120_poste_non_lie': 'Ce poste n’est pas associé à un serveur.',
    'transfert56120_envoi_impossible': 'Le serveur n’a pas pu être joint : la connexion chiffrée sera renvoyée au prochain contact.',
}


def ensure_schema(desk):
    desk.db.executescript(SCHEMA)


def _iso():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _b64(b):
    return base64.urlsafe_b64encode(bytes(b)).decode('ascii').rstrip('=')


def _d64(t):
    t = str(t or '')
    return base64.urlsafe_b64decode(t + '=' * (-len(t) % 4))


def _canon(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def _horloge():
    from . import microsoft56103 as ms
    return ms.HORLOGE()


# ================================================================================================ serveur
def postes_associes(desk, compte):
    try:
        return [dict(r) for r in desk.db.execute("SELECT id, libelle FROM poste56109_postes WHERE utilisateur=? AND etat='associe'", (str(compte),))]
    except Exception:   # noqa: BLE001 — table absente : aucun poste
        return []


def demander(desk, compte, capacites):
    """Serveur : demande de connexion Microsoft à faire sur un poste associé de ``compte``."""
    from . import microsoft56103 as ms
    ensure_schema(desk)
    caps = sorted({str(c) for c in (capacites or []) if isinstance(c, str)})
    ms.portees(caps)                                   # garde-fou : capacité inconnue ou portée interdite refusée avant tout
    cid = ms._exiger_client(desk)
    if not postes_associes(desk, compte):
        raise Stop('transfert56120_aucun_poste')
    t = _horloge()
    desk.db.execute("UPDATE transfert56120_demandes SET etat='annulee', motif='remplacee', maj=? WHERE compte=? AND etat IN ('attente','livree')", (_iso(), str(compte)))
    ident = 'tr-' + uuid.uuid4().hex
    desk.db.execute('INSERT INTO transfert56120_demandes(id, compte, capacites, client, etat, expire, cree, maj) VALUES(?,?,?,?,?,?,?,?)',
                    (ident, str(compte), ' '.join(caps), cid, 'attente', t + DUREE, _iso(), _iso()))
    desk.db.commit()
    desk.audit('transfert56120_demande', {'compte': str(compte), 'capacites': caps})
    return vue_demande(desk, ident)


def vue_demande(desk, ident):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM transfert56120_demandes WHERE id=?', (str(ident),)).fetchone()
    if not r:
        raise Stop('transfert56120_demande_inconnue')
    r = dict(r)
    if r['etat'] in ('attente', 'livree') and r['expire'] < _horloge():
        desk.db.execute("UPDATE transfert56120_demandes SET etat='expiree', maj=? WHERE id=?", (_iso(), r['id']))
        desk.db.commit()
        r['etat'] = 'expiree'
    return {'demande': r['id'], 'etat': r['etat'], 'libelle': ETATS.get(r['etat'], r['etat']), 'capacites': r['capacites'].split(),
            'motif': r['motif']}


def derniere(desk, compte):
    ensure_schema(desk)
    r = desk.db.execute('SELECT id FROM transfert56120_demandes WHERE compte=? ORDER BY cree DESC LIMIT 1', (str(compte),)).fetchone()
    return vue_demande(desk, r['id']) if r else None


def _signee(desk, r):
    from .liaison56103 import identite
    ident = identite(desk.c['state_dir'])
    charge = {'demande': r['id'], 'compte': r['compte'], 'capacites': r['capacites'], 'client': r['client'], 'expire': int(r['expire']),
              'serveur': ident.id, 'cle_echange': _b64(ident.cle_echange)}
    return {'charge': charge, 'signature': _b64(ident.signer(_canon(charge)))}


def pour_poste(desk, poste):
    """Battement : demandes en attente du compte de ce poste, signées par le serveur (au plus cinq)."""
    ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT * FROM transfert56120_demandes WHERE compte=? AND etat IN ('attente','livree') AND expire>? ORDER BY cree LIMIT 5",
                             (str(poste['utilisateur']), _horloge())).fetchall():
        r = dict(r)
        if r['etat'] == 'attente':
            desk.db.execute("UPDATE transfert56120_demandes SET etat='livree', poste=?, maj=? WHERE id=? AND etat='attente'", (poste['id'], _iso(), r['id']))
        out.append(_signee(desk, r))
    desk.db.commit()
    return out


def recevoir(desk, poste, corps):
    """Route signée ``connexion_recue`` : boîte chiffrée (ou refus) d'un poste associé du même compte ; une demande ne sert qu'une fois."""
    from . import microsoft56103 as ms
    from .liaison56103 import dechiffrer_secret, identite
    ensure_schema(desk)
    ident = str(corps.get('demande') or '')[:64]
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        r = desk.db.execute("SELECT * FROM transfert56120_demandes WHERE id=? AND compte=? AND etat IN ('attente','livree')", (ident, str(poste['utilisateur']))).fetchone()
        if not r or r['expire'] < _horloge():
            raise Stop('transfert56120_demande_inconnue')
        desk.db.execute("UPDATE transfert56120_demandes SET etat='recue', poste=?, maj=? WHERE id=?", (poste['id'], _iso(), ident))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    r = dict(r)

    def clore(etat, motif=''):
        desk.db.execute('UPDATE transfert56120_demandes SET etat=?, motif=?, maj=? WHERE id=?', (etat, motif[:80], _iso(), ident))
        desk.db.commit()
        desk.audit('transfert56120_' + etat, {'compte': r['compte'], 'motif': motif[:80]})
        return {'demande': ident, 'etat': etat, 'motif': motif[:80]}

    if corps.get('refus'):
        return clore('refusee', 'refus_sur_le_poste')
    boite = corps.get('boite')
    if not isinstance(boite, dict):
        return clore('refusee', 'boite_absente')
    try:
        clair = json.loads(dechiffrer_secret(identite(desk.c['state_dir']), boite, ident, NOM))
        renouvellement = str(clair.get('r') or '')
    except (Stop, ValueError, TypeError, AttributeError):
        return clore('refusee', 'transfert56120_indechiffrable')
    if not renouvellement:
        return clore('refusee', 'transfert56120_indechiffrable')
    cid = ms.client_id(desk)
    if cid != r['client']:
        return clore('refusee', 'microsoft56103_connexion_modifiee')
    caps = r['capacites'].split()
    try:
        row = ms._preparer_connexion(desk, r['compte'], cid)
        tentative = 'tp-' + uuid.uuid4().hex
        row = ms._nouvelle_tentative(desk, row, tentative)
        jeton = ms._formulaire(ms._point('token'), {'client_id': cid, 'grant_type': 'refresh_token', 'refresh_token': renouvellement,
                                                    'scope': ms.portees(caps)})
        ms._finaliser(desk, row['id'], row['generation'], jeton, 'poste', cid, tentative=tentative)
    except Stop as ex:
        return clore('refusee', str(ex).split(':')[0])
    finally:
        renouvellement = ''
    return clore('active')


# ================================================================================================ poste
def _lien(desk):
    from .delegation56118 import lien
    li = lien(desk)
    if not li or li['etat'] not in ('associe', 'a_approuver'):
        raise Stop('transfert56120_poste_non_lie')
    return dict(li)


def recevoir_demandes(desk, li, demandes):
    """Poste (battement) : chaque demande doit être signée par LA clé du serveur enregistrée à l'association ; sinon ignorée."""
    from .liaison56103 import _verifier
    ensure_schema(desk)
    gardees = 0
    for d in (demandes or [])[:5]:
        if not isinstance(d, dict) or not isinstance(d.get('charge'), dict):
            continue
        c = d['charge']
        try:
            ok = _verifier(_d64(li['cle_serveur']), _d64(d.get('signature')), _canon(c))
        except (ValueError, TypeError):
            ok = False
        if not ok or c.get('serveur') != li['serveur_id'] or not re.fullmatch(r'tr-[0-9a-f]{32}', str(c.get('demande') or '')):
            continue
        desk.db.execute('INSERT OR IGNORE INTO transfert56120_poste(id, serveur, compte, capacites, client, cle_echange, expire, etat, cree, maj) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?)', (c['demande'], c['serveur'], str(c.get('compte') or '')[:120], str(c.get('capacites') or '')[:200],
                                                        str(c.get('client') or '')[:64], str(c.get('cle_echange') or '')[:80], float(c.get('expire') or 0),
                                                        'a_consentir', _iso(), _iso()))
        gardees += 1
    desk.db.commit()
    return gardees


def a_consentir(desk):
    ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT id, compte, capacites, etat, expire, motif FROM transfert56120_poste WHERE etat IN ('a_consentir','en_cours','a_envoyer') "
                             "ORDER BY cree DESC LIMIT 5").fetchall():
        etat = r['etat'] if r['expire'] > _horloge() else 'expiree'
        out.append({'id': r['id'], 'compte': r['compte'], 'capacites': r['capacites'].split(), 'etat': etat, 'libelle': ETATS_POSTE.get(etat, etat)})
    return out


def lancer(desk, ident, ecouter=None):
    """Poste : la personne accepte ; rend l'adresse de la page Microsoft (PKCE, retour sur l'écoute locale ``ecouter`` ou ``ecouter_retour``)."""
    from urllib.parse import urlencode
    from . import microsoft56103 as ms
    from .adaptateurs5652 import pkce_pair
    ensure_schema(desk)
    r = desk.db.execute("SELECT * FROM transfert56120_poste WHERE id=? AND etat IN ('a_consentir','en_cours')", (str(ident),)).fetchone()
    if not r or r['expire'] < _horloge():
        raise Stop('transfert56120_demande_inconnue')
    portees = ms.portees(r['capacites'].split())       # garde-fou côté poste aussi
    if not ms.GUID.match(r['client']):
        raise Stop('transfert56120_demande_inconnue')
    verificateur, defi = pkce_pair()
    etat = secrets.token_urlsafe(32)
    port = (ecouter or (lambda: ms.ecouter_retour(desk.c, traiter=lambda args: _retour_html(desk.c, args))))()
    redirect = 'http://localhost:%d%s' % (port, ms.CHEMIN_RETOUR)
    desk.db.execute("UPDATE transfert56120_poste SET etat='en_cours', etat_hash=?, verificateur=?, redirect=?, maj=? WHERE id=?",
                    (ms._hache(etat), verificateur, redirect, _iso(), r['id']))
    desk.db.commit()
    requete = {'client_id': r['client'], 'response_type': 'code', 'redirect_uri': redirect, 'response_mode': 'query', 'scope': portees, 'state': etat,
               'code_challenge': defi, 'code_challenge_method': 'S256', 'prompt': 'select_account'}
    return {'url': ms._point('authorize') + '?' + urlencode(requete), 'expire_secondes': int(r['expire'] - _horloge())}


def _retour_html(config, args):
    from .desk import Desk
    desk = Desk(config)
    try:
        terminer(desk, args)
        return 'Connexion transmise au serveur', 'La connexion Microsoft a été chiffrée pour le serveur du cabinet et lui a été transmise.', True
    except Stop as ex:
        code = str(ex).split(':')[0]
        from . import microsoft56103 as ms
        return 'Connexion non aboutie', MESSAGES.get(code) or ms.MESSAGES.get(code, 'Connexion Microsoft impossible.'), code != 'microsoft56103_etat_invalide'
    finally:
        desk.db.close()


def terminer(desk, args, transport=None):
    """Poste : retour de Microsoft ; échange du code SUR LE POSTE, chiffrement immédiat pour le serveur, envoi par la route signée."""
    from . import microsoft56103 as ms
    from .liaison56103 import chiffrer_secret
    ensure_schema(desk)
    etat, code = str(args.get('state') or ''), str(args.get('code') or '')
    if not etat or len(etat) > 200 or len(code) > 4000:
        raise Stop('microsoft56103_etat_invalide')
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        r = desk.db.execute("SELECT * FROM transfert56120_poste WHERE etat_hash=? AND etat='en_cours'", (ms._hache(etat),)).fetchone()
        if r:
            desk.db.execute("UPDATE transfert56120_poste SET etat_hash='', verificateur='', maj=? WHERE id=?", (_iso(), r['id']))   # usage unique
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    if not r:
        raise Stop('microsoft56103_etat_invalide')
    r = dict(r)
    if r['expire'] < _horloge():
        desk.db.execute("UPDATE transfert56120_poste SET etat='expiree', maj=? WHERE id=?", (_iso(), r['id']))
        desk.db.commit()
        raise Stop('microsoft56103_etat_expire')
    if args.get('error') or not code:
        _envoyer(desk, r['id'], {'demande': r['id'], 'refus': True}, 'refusee', transport)
        raise Stop('microsoft56103_autorisation_refusee')
    jeton = ms._formulaire(ms._point('token'), {'client_id': r['client'], 'grant_type': 'authorization_code', 'code': code, 'redirect_uri': r['redirect'],
                                                'code_verifier': r['verificateur'], 'scope': ms.portees(r['capacites'].split())})
    if ms.interdites(str(jeton.get('scope') or '').split()):
        _envoyer(desk, r['id'], {'demande': r['id'], 'refus': True}, 'refusee', transport)
        raise Stop('microsoft56103_portee_interdite_accordee')
    renouvellement = str(jeton.get('refresh_token') or '')
    if not renouvellement:
        raise Stop('microsoft56103_jeton_renouvellement_absent')
    boite = chiffrer_secret(json.dumps({'r': renouvellement}), r['serveur'], _d64(r['cle_echange']), r['id'], NOM)
    jeton, renouvellement = {}, ''                    # rien en clair ne reste sur le poste
    desk.db.execute("UPDATE transfert56120_poste SET etat='a_envoyer', boite=?, maj=? WHERE id=?", (json.dumps(boite), _iso(), r['id']))
    desk.db.commit()
    return _envoyer(desk, r['id'], {'demande': r['id'], 'boite': boite}, 'envoyee', transport)


def _envoyer(desk, ident, corps, etat_ok, transport=None):
    from .delegation56118 import _signe
    li = _lien(desk)
    statut, rep = _signe(desk, li, 'connexion_recue', corps, transport)
    if statut != 200:
        desk.db.execute('UPDATE transfert56120_poste SET motif=?, maj=? WHERE id=?', ('envoi_%d' % int(statut or 0), _iso(), ident))
        desk.db.commit()
        raise Stop('transfert56120_envoi_impossible')
    desk.db.execute("UPDATE transfert56120_poste SET etat=?, boite='', motif=?, maj=? WHERE id=?", (etat_ok, str(rep.get('etat') or '')[:40], _iso(), ident))
    desk.db.commit()
    return {'etat': etat_ok, 'serveur': str(rep.get('etat') or ''), 'libelle': ETATS_POSTE.get(etat_ok, etat_ok)}


def renvoyer(desk, transport=None):
    """Poste (battement suivant) : boîtes chiffrées non encore remises ; jamais rien de nouveau demandé à Microsoft."""
    ensure_schema(desk)
    for r in desk.db.execute("SELECT id, boite FROM transfert56120_poste WHERE etat='a_envoyer' AND boite<>''").fetchall():
        try:
            _envoyer(desk, r['id'], {'demande': r['id'], 'boite': json.loads(r['boite'])}, 'envoyee', transport)
        except Stop:
            break


def refuser(desk, ident, transport=None):
    ensure_schema(desk)
    r = desk.db.execute("SELECT id FROM transfert56120_poste WHERE id=? AND etat IN ('a_consentir','en_cours')", (str(ident),)).fetchone()
    if not r:
        raise Stop('transfert56120_demande_inconnue')
    return _envoyer(desk, r['id'], {'demande': r['id'], 'refus': True}, 'refusee', transport)

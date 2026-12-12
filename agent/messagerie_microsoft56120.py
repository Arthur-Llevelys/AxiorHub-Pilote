"""5.6.120 (lot S2) : messagerie Microsoft 365 / Outlook.com sans mot de passe — lecture IMAP et envoi SMTP par jeton OAuth (SASL XOAUTH2).

Pourquoi
--------
Microsoft désactive par défaut, fin décembre 2026, l'authentification de base (mot de passe) de SMTP AUTH dans Exchange Online (annonce
de l'équipe Exchange du 27/01/2026) ; l'IMAP par mot de passe y est déjà refusé. AxiorHub lit et envoie donc la boîte du cabinet hébergée chez
Microsoft par jeton : ``AUTHENTICATE XOAUTH2`` (IMAP) et ``AUTH XOAUTH2`` (SMTP), chaîne ``user=<boîte>^Aauth=Bearer <jeton>^A^A`` encodée en
base64 (page Microsoft « Authenticate an IMAP, POP or SMTP connection using OAuth »).

Une connexion distincte de la connexion Graph (``microsoft56103``)
------------------------------------------------------------------
- Un jeton Microsoft vaut pour UNE ressource : l'échange du code et le renouvellement ne portent que les portées d'une seule ressource
  (plus ``openid``, ``profile``, ``email``). La connexion « messagerie » ne demande donc que la ressource Exchange
  (``https://outlook.office.com/IMAP.AccessAsUser.All`` et/ou ``https://outlook.office.com/SMTP.Send``), plus ``offline_access`` et les
  portées OpenID ; jamais ``User.Read`` ni aucune portée Graph. Elle a ses tables, son coffre (``vault/messagerie56120/<id>``) et ses
  tentatives ; la connexion Graph de chaque personne n'est jamais touchée.
- Garde-fou : ``SMTP.Send`` et ``IMAP.AccessAsUser.All`` ne sont admises QUE par ce module ; ``microsoft56103.INTERDITES`` les garde pour
  toute connexion Graph (et refuse aussi leur forme préfixée ``https://outlook.office.com/…``). ``Mail.Send`` et toutes les autres portées
  interdites (POP, EWS, EAS, boîtes partagées…) restent refusées ici aussi, à la demande et à la réponse de Microsoft.
- Une connexion par boîte du cabinet (``mail.username``), reliée par un administrateur ; le compte relié doit être celui de la boîte
  (identité lue dans le jeton d'identité OpenID rendu par le point de jeton : ``preferred_username`` ou ``email``). Sinon : refus, rien
  n'est enregistré. Exchange vérifie de toute façon que le jeton correspond à ``user=`` à chaque connexion.
- Réutilise l'infrastructure de ``microsoft56103`` : identifiant client (application intégrée ou celle du serveur), transport limité à
  ``login.microsoftonline.com`` (faux Microsoft des tests : ``microsoft56103.TRANSPORT``), coffre chiffré, écoute locale du retour (poste,
  PKCE S256), code d'appareil (serveur, en secours), états « À reconnecter ».

Jetons
------
Chiffrés au coffre, jamais en base, au journal ni dans un message d'erreur. Renouvelés avant l'expiration (marge de 2 minutes, plus 30 s),
sous verrou et bail ; Microsoft remplace le jeton de renouvellement à chaque usage. ``invalid_grant``, ``interaction_required`` ou
``consent_required`` : « À reconnecter », plus aucune lecture ni aucun envoi. Une authentification refusée par le serveur est essayée une
seconde fois avec un jeton neuf, puis refusée : rien n'est parti (jamais un « envoi incertain »).

Réglage
-------
``mail.authentification`` : ``mot_de_passe`` (défaut, inchangé) ou ``microsoft``. En ``microsoft``, IMAP et SMTP passent par XOAUTH2 et
aucun mot de passe n'est lu ; le jeton n'est remis qu'aux serveurs de Microsoft (``HOTES_IMAP``, ``HOTES_SMTP``), toujours sous TLS.
``mail._state_dir`` (ajouté en mémoire au chargement de la configuration, jamais écrit) permet à ``mailbox.Mailbox`` de trouver le coffre.

Avertissement
-------------
Un réglage par mot de passe sur ``smtp.office365.com`` / ``smtp-mail.outlook.com`` (ou IMAP ``outlook.office365.com``) affiche « Microsoft
coupe cet envoi par mot de passe fin décembre 2026 : passer à la connexion Microsoft » (Paramètres et « État du système »), avec le texte
à transmettre à l'administrateur Microsoft 365 (``TEXTE_ADMINISTRATEUR``).
"""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlencode
import uuid

from .common import Stop
from . import microsoft56103 as ms

RESSOURCE = 'https://outlook.office.com'
PORTEE_IMAP = RESSOURCE + '/IMAP.AccessAsUser.All'
PORTEE_SMTP = RESSOURCE + '/SMTP.Send'
OIDC = ('openid', 'profile', 'email')
BASE = ('offline_access',)
CAPACITES = {'lecture': (PORTEE_IMAP,), 'envoi': (PORTEE_SMTP,)}
LIBELLES = {'lecture': 'Lire la boîte (IMAP)', 'envoi': 'Envoyer depuis la boîte (SMTP), toujours après votre validation'}
PROPRES = frozenset(p.lower() for p in (PORTEE_IMAP, PORTEE_SMTP))
# garde-fou : les deux seules portées Exchange propres à cette connexion sont retirées ; tout le reste de la liste de microsoft56103 reste refusé
INTERDITES = frozenset(ms.INTERDITES - {'smtp.send', 'imap.accessasuser.all'})
HOTES_IMAP = ('outlook.office365.com', 'outlook.office.com', 'imap-mail.outlook.com')
HOTES_SMTP = ('smtp.office365.com', 'smtp-mail.outlook.com')
MODES_AUTH = ('mot_de_passe', 'microsoft')
DUREE_ETAT = ms.DUREE_ETAT
MARGE = ms.MARGE
BAIL = ms.BAIL_RENOUVELLEMENT
ETATS = {'en_attente': 'Connexion en attente', 'active': 'Connecté', 'a_reconnecter': 'À reconnecter', 'deconnectee': 'Déconnecté'}

AVERTISSEMENT_SMTP = 'Microsoft coupe cet envoi par mot de passe fin décembre 2026 : passer à la connexion Microsoft.'
AVERTISSEMENT_IMAP = 'Microsoft refuse déjà la lecture IMAP par mot de passe pour ses boîtes : passer à la connexion Microsoft.'
TEXTE_ADMINISTRATEUR = (
    'Bonjour,\n\nAxiorHub Pilote lit et envoie les courriels de la boîte {boite} par une connexion Microsoft sans mot de passe (OAuth 2.0, '
    'protocoles IMAP et SMTP AUTH). Pour que cela fonctionne :\n'
    '1. Laissez « SMTP authentifié » activé pour cette boîte (Centre d’administration Microsoft 365 › Utilisateurs actifs › l’utilisateur › '
    'Courrier › Gérer les applications de messagerie), ou en PowerShell : Set-CASMailbox -Identity {boite} -SmtpClientAuthenticationDisabled $false. '
    'Le protocole SMTP AUTH reste nécessaire même avec OAuth ; les « paramètres de sécurité par défaut » de Microsoft Entra le coupent entièrement.\n'
    '2. Laissez IMAP activé pour cette boîte (même écran : « IMAP »).\n'
    '3. Si les utilisateurs ne peuvent pas consentir eux-mêmes aux applications, accordez à l’application « AxiorHub Pilote » les autorisations '
    'déléguées IMAP.AccessAsUser.All et SMTP.Send d’Office 365 Exchange Online.\n'
    '4. Fin décembre 2026, Microsoft désactive par défaut l’envoi SMTP AUTH par mot de passe (authentification de base) ; jusqu’au passage à la '
    'connexion Microsoft, vous pouvez le réactiver pour la boîte (Microsoft a annoncé que la date de suppression définitive serait donnée au second '
    'semestre 2027).\n\nMerci.')

MESSAGES = {
    'messagerie56120_indisponible': ms.MESSAGE_INDISPONIBLE,
    'messagerie56120_capacite_inconnue': 'Usage de la messagerie Microsoft inconnu : choisissez la lecture, l’envoi ou les deux.',
    'messagerie56120_portee_interdite': 'Autorisation refusée par AxiorHub : seules la lecture IMAP et l’envoi SMTP de la boîte sont demandés.',
    'messagerie56120_portee_interdite_accordee': 'Microsoft a accordé une autorisation qu’AxiorHub refuse (envoi par Graph, autre protocole ou accès '
                                                 'trop large) : connexion non enregistrée.',
    'messagerie56120_aucune_capacite_accordee': 'Microsoft n’a accordé ni la lecture IMAP ni l’envoi SMTP : un administrateur Microsoft 365 doit '
                                                'peut-être d’abord donner son consentement.',
    'messagerie56120_boite_absente': 'Aucune boîte n’est réglée : indiquez d’abord l’identifiant de la messagerie (adresse complète de la boîte).',
    'messagerie56120_compte_different': 'Le compte Microsoft choisi n’est pas celui de la boîte réglée dans AxiorHub : reconnectez-vous avec le compte '
                                        'de cette boîte (rien n’a été enregistré).',
    'messagerie56120_identite_illisible': 'Compte Microsoft illisible dans la réponse de Microsoft : connexion non enregistrée.',
    'messagerie56120_jeton_renouvellement_absent': 'Microsoft n’a pas fourni d’accès durable : recommencez la connexion.',
    'messagerie56120_etat_invalide': 'Retour de Microsoft non reconnu ou déjà utilisé : recommencez la connexion.',
    'messagerie56120_etat_expire': 'La connexion a expiré (10 minutes) : recommencez.',
    'messagerie56120_autorisation_refusee': 'Autorisation refusée sur la page Microsoft : rien n’a été relié.',
    'messagerie56120_tentative_remplacee': 'Une nouvelle connexion a été lancée depuis : ce retour de Microsoft est ignoré.',
    'messagerie56120_connexion_modifiee': 'La connexion a changé pendant l’opération : recommencez.',
    'messagerie56120_non_connecte': 'Messagerie Microsoft non reliée : connectez la boîte dans Paramètres › Connexions.',
    'messagerie56120_reconnexion_requise': 'Autorisation Microsoft de la messagerie retirée ou expirée : reconnectez la boîte (rien n’a été lu ni envoyé).',
    'messagerie56120_capacite_non_accordee': 'Cette autorisation Microsoft (lecture ou envoi) n’a pas été accordée : reconnectez en la demandant.',
    'messagerie56120_renouvellement_en_cours': 'Renouvellement de l’accès Microsoft en cours : réessayez dans un instant.',
    'messagerie56120_hote_non_microsoft': 'Le serveur réglé n’est pas un serveur de Microsoft : la connexion Microsoft n’y est jamais utilisée. '
                                          'Indiquez outlook.office365.com (lecture) et smtp.office365.com (envoi).',
    'messagerie56120_imap_refuse': 'Microsoft refuse la lecture de la boîte avec ce jeton : vérifiez qu’IMAP est activé pour la boîte, ou reconnectez-la.',
    'messagerie56120_smtp_refuse': 'Microsoft refuse l’envoi avec ce jeton : rien n’est parti. Vérifiez que « SMTP authentifié » est activé pour la boîte, '
                                   'ou reconnectez-la.',
    'messagerie56120_smtp_auth_desactive': 'SMTP AUTH est désactivé pour cette boîte ou pour l’organisation Microsoft 365 : rien n’est parti. Transmettez '
                                           'le texte prévu à l’administrateur Microsoft 365.',
    'messagerie56120_smtp_xoauth2_absent': 'Le serveur d’envoi ne propose pas la connexion par jeton (XOAUTH2) : rien n’est parti.',
    'messagerie56120_serveur_injoignable': 'Serveur de Microsoft injoignable : réessayez plus tard (rien n’a été envoyé).',
    'messagerie56120_mode_inconnu': 'Mode d’authentification inconnu : mot_de_passe ou microsoft.',
    'messagerie56120_mode_non_pret': 'Connectez d’abord la boîte avec Microsoft (lecture et, si l’envoi est réglé, envoi) avant de choisir ce mode.',
    'messagerie56120_flux_public_refuse': ms.MESSAGES['microsoft56103_flux_public_refuse'],
    'messagerie56120_port_local_indisponible': ms.MESSAGES['microsoft56103_port_local_indisponible'],
    'messagerie56120_appareil_inconnu': 'Code d’appareil non reconnu : demandez-en un nouveau.',
    'messagerie56120_appareil_attente': ms.MESSAGES['microsoft56103_appareil_attente'],
    'messagerie56120_appareil_refuse': ms.MESSAGES['microsoft56103_appareil_refuse'],
    'messagerie56120_appareil_expire': ms.MESSAGES['microsoft56103_appareil_expire'],
    'messagerie56120_appareil_annule': ms.MESSAGES['microsoft56103_appareil_annule'],
    'messagerie56120_reponse_invalide': ms.MESSAGES['microsoft56103_reponse_invalide'],
    'messagerie56120_envoi_non_regle': 'Aucun serveur d’envoi (SMTP) n’est réglé : rien à tester.',
    'messagerie56120_lecture_non_reglee': 'La lecture de la messagerie n’est pas activée : rien à tester.',
}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS messagerie56120_connexions(id TEXT PRIMARY KEY, cabinet_id TEXT NOT NULL DEFAULT 'cabinet', boite TEXT NOT NULL,
  par TEXT NOT NULL DEFAULT '', compte TEXT NOT NULL DEFAULT '', compte_id TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, portees TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT '', client TEXT NOT NULL DEFAULT '', generation INTEGER NOT NULL DEFAULT 1, tentative TEXT NOT NULL DEFAULT '',
  jeton_version INTEGER NOT NULL DEFAULT 0, expire REAL NOT NULL DEFAULT 0, bail REAL NOT NULL DEFAULT 0, erreur TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1, cree TEXT NOT NULL, maj TEXT NOT NULL, UNIQUE(cabinet_id, boite));
CREATE TABLE IF NOT EXISTS messagerie56120_tentatives(id TEXT PRIMARY KEY, connexion_id TEXT NOT NULL, par TEXT NOT NULL, mode TEXT NOT NULL,
  etat_hash TEXT NOT NULL DEFAULT '', capacites TEXT NOT NULL, redirect TEXT NOT NULL DEFAULT '', client TEXT NOT NULL, generation INTEGER NOT NULL,
  code_utilisateur TEXT NOT NULL DEFAULT '', adresse TEXT NOT NULL DEFAULT '', intervalle INTEGER NOT NULL DEFAULT 5, prochain REAL NOT NULL DEFAULT 0,
  expire REAL NOT NULL, etat TEXT NOT NULL DEFAULT 'en_attente', erreur TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, maj TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS messagerie56120_tentatives_hash ON messagerie56120_tentatives(etat_hash);
'''
_VERROUS, _VERROU = {}, threading.Lock()
FABRIQUE_SMTP = None      # tests et parcours : fabrique de connexion SMTP (faux serveur) pour « Tester l'envoi » ; jamais d'envoi ici


def ensure_schema(desk):
    """Création idempotente et additive, appelée au démarrage (``Desk``) ; jamais pendant un GET."""
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def _table_presente(db):
    try:
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='messagerie56120_connexions'").fetchone())
    except sqlite3.Error:
        return False


def _iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _hache(valeur):
    return hashlib.sha256(str(valeur).encode('utf-8')).hexdigest()


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0], '')


# ------------------------------------------------------------------------------------------------ portées
def court(portee):
    """Nom court d'une portée, ressource retirée (``https://outlook.office.com/SMTP.Send`` -> ``smtp.send``)."""
    p = str(portee or '').strip()
    return (p.rsplit('/', 1)[-1] if '://' in p else p).lower()


def interdite(portee):
    """Vrai pour toute portée que cette connexion refuse : interdite partout (Mail.Send, POP, EWS…), portée Graph ou d'une autre ressource."""
    p = str(portee or '').strip().lower()
    if not p or p in OIDC or p in BASE or p in PROPRES:
        return False
    return True


def portees(capacites):
    """Portées demandées à l'autorisation et à l'échange du code : OpenID (identité), ``offline_access`` et la ressource Exchange seule."""
    voulues = sorted(set(capacites or ()))
    if not voulues or any(c not in CAPACITES for c in voulues):
        raise Stop('messagerie56120_capacite_inconnue')
    liste = list(OIDC) + list(BASE) + sorted({p for c in voulues for p in CAPACITES[c]})
    if any(interdite(p) or court(p) in INTERDITES for p in liste):
        raise Stop('messagerie56120_portee_interdite')
    return ' '.join(liste)


def portees_renouvellement(capacites):
    """Renouvellement : la ressource Exchange seule (plus ``offline_access``) ; jamais une portée Graph ni ``User.Read``."""
    return ' '.join(list(BASE) + sorted({p for c in capacites for p in CAPACITES.get(c, ())}))


def capacites_accordees(texte):
    accordees = {str(p).strip().lower() for p in str(texte or '').split()}
    return [c for c, ps in CAPACITES.items() if all(p.lower() in accordees for p in ps)]


def _controler_accordees(texte):
    """Garde-fou sur la réponse de Microsoft : une portée interdite (Mail.Send, POP, EWS…) refuse tout ; rend les capacités utiles."""
    for p in str(texte or '').split():
        if court(p) in INTERDITES or (p.lower().startswith(ms.GRAPH) and court(p) in ms.INTERDITES):
            raise Stop('messagerie56120_portee_interdite_accordee')
    return capacites_accordees(texte)


# ------------------------------------------------------------------------------------------------ réglage de la boîte
def mode_auth(section):
    """``microsoft`` ou ``mot_de_passe`` (défaut) pour une section ``mail`` ou ``smtp`` de la configuration."""
    return 'microsoft' if str((section or {}).get('authentification') or '').strip().lower() == 'microsoft' else 'mot_de_passe'


def valider_reglage(valeur):
    """Valeur de ``mail.authentification`` pour l'enregistrement des réglages (``config567``) : ``mot_de_passe`` ou ``microsoft``."""
    v = str(valeur or 'mot_de_passe').strip().lower()
    if v not in MODES_AUTH:
        raise Stop('messagerie56120_mode_inconnu')
    return v


OPTIONS = (('mot_de_passe', 'Mot de passe (ou mot de passe d’application)'), ('microsoft', 'Connexion Microsoft, sans mot de passe (Microsoft 365, Outlook.com)'))


def boite(c):
    """Adresse de la boîte du cabinet (identifiant de la messagerie) d'une configuration complète ; '' si aucune."""
    mail = (c or {}).get('mail') or {}
    smtp = mail.get('smtp') or (c or {}).get('smtp') or {}
    for valeur in (mail.get('username') if mail.get('enabled', True) is not False else '', smtp.get('username'), mail.get('username'), mail.get('from_address')):
        v = str(valeur or '').strip().lower()
        if re.fullmatch(r'[^@\s\x00-\x20]+@[^@\s\x00-\x20]+', v):
            return v
    return ''


def _smtp_section(c):
    mail = (c or {}).get('mail') or {}
    return dict(mail.get('smtp') or (c or {}).get('smtp') or {})


def hote_microsoft_imap(hote):
    return str(hote or '').strip().lower().rstrip('.') in HOTES_IMAP


def hote_microsoft_smtp(hote):
    return str(hote or '').strip().lower().rstrip('.') in HOTES_SMTP


def capacites_reglees(c):
    """Capacités utiles d'après les réglages : lecture si la messagerie est active sur un serveur IMAP de Microsoft ; envoi si un serveur
    SMTP de Microsoft est réglé. Rien si aucun des deux (la connexion Microsoft n'aurait aucun usage)."""
    mail = (c or {}).get('mail') or {}
    smtp = _smtp_section(c)
    caps = []
    if mail.get('enabled', True) is not False and hote_microsoft_imap(mail.get('host')):
        caps.append('lecture')
    if smtp.get('host') and hote_microsoft_smtp(smtp.get('host')) and smtp.get('enabled', True) is not False:
        caps.append('envoi')
    return caps


# ------------------------------------------------------------------------------------------------ avertissement (fin de SMTP AUTH par mot de passe)
def avertissements(c):
    """Avertissements à afficher : liste de {'cle', 'texte'} (``smtp`` et/ou ``imap``) ; vide en mode Microsoft ou hors Microsoft."""
    mail = (c or {}).get('mail') or {}
    if mode_auth(mail) == 'microsoft':
        return []
    out = []
    smtp = _smtp_section(c)
    if smtp.get('host') and hote_microsoft_smtp(smtp.get('host')) and mode_auth(smtp) != 'microsoft':
        out.append({'cle': 'smtp', 'texte': AVERTISSEMENT_SMTP})
    if mail.get('enabled', True) is not False and hote_microsoft_imap(mail.get('host')):
        out.append({'cle': 'imap', 'texte': AVERTISSEMENT_IMAP})
    return out


def texte_administrateur(c):
    return TEXTE_ADMINISTRATEUR.format(boite=boite(c) or 'de la boîte du cabinet')


def avertissement_html(desk, prefix, avec_texte=True):
    """Bandeau d'avertissement (Paramètres et « État du système ») ; '' quand rien n'est à signaler. Lecture seule, aucun appel réseau."""
    from html import escape as e
    liste = avertissements(getattr(desk, 'c', None) or {})
    if not liste:
        return ''
    lien = prefix + '/parametres?rubrique=connexions#messagerie56120'
    texte = ''
    if avec_texte and any(a['cle'] == 'smtp' for a in liste):
        texte = ('<details class="mm120-admin"><summary>Texte à transmettre à l’administrateur Microsoft 365</summary>'
                 '<textarea readonly rows="12" class="mm120-texte" aria-label="Texte à transmettre à l’administrateur Microsoft 365">%s</textarea></details>'
                 % e(texte_administrateur(desk.c)))
    return ('<div class="ax-alert mm120-avertissement" role="status" data-mm120="avertissement">%s<p><a class="ax-btn" href="%s">Se connecter avec Microsoft '
            'pour la messagerie</a></p>%s</div>') % (''.join('<p><strong>%s</strong></p>' % e(a['texte']) for a in liste), e(lien, quote=True), texte)


# ------------------------------------------------------------------------------------------------ accès hors requête (Mailbox, envoi)
class _Bureau:
    """Accès minimal à la base et au coffre pour un appelant qui n'a que la section ``mail`` de la configuration (``Mailbox``, envoi) :
    sa propre connexion SQLite, fermée après usage ; aucune transaction tenue pendant un appel réseau."""

    def __init__(self, state_dir):
        self.c = {'state_dir': str(state_dir)}
        self.db = sqlite3.connect(str(Path(state_dir) / 'desk.sqlite3'), timeout=15)
        self.db.row_factory = sqlite3.Row

    def audit(self, action, data):
        try:
            self.db.execute('INSERT INTO audit VALUES(NULL,?,?,?)', (_iso(), action, json.dumps(data)))
            self.db.commit()
        except sqlite3.Error:
            self.db.rollback()

    def fermer(self):
        try:
            self.db.close()
        except sqlite3.Error:
            pass


# ------------------------------------------------------------------------------------------------ coffre
def _vault(desk, conn_id, nom):
    return Path(desk.c['state_dir']) / 'vault' / 'messagerie56120' / re.sub(r'[^A-Za-z0-9_-]', '', str(conn_id)) / (nom + '.secret')


def _effacer(desk, conn_id, noms):
    for nom in noms:
        chemin = _vault(desk, conn_id, nom)
        if chemin.is_file():
            chemin.unlink()   # jeton local dont la connexion est terminée : rien d'autre n'est effacé


# ------------------------------------------------------------------------------------------------ connexions
def connexion(desk, adresse):
    if not _table_presente(desk.db):
        return None
    row = desk.db.execute("SELECT * FROM messagerie56120_connexions WHERE cabinet_id='cabinet' AND boite=?", (str(adresse or '').lower(),)).fetchone()
    return dict(row) if row else None


def lire(desk, conn_id):
    row = desk.db.execute('SELECT * FROM messagerie56120_connexions WHERE id=?', (str(conn_id or ''),)).fetchone()
    if not row:
        raise Stop('messagerie56120_non_connecte')
    return dict(row)


def capacites(row):
    return capacites_accordees((row or {}).get('portees')) if row and row.get('etat') == 'active' else []


def vue(row):
    """Vue sans secret d'une connexion."""
    if not row:
        return {'etat': 'absente', 'libelle': 'Non connecté', 'capacites': [], 'compte': '', 'boite': ''}
    return {'id': row['id'], 'boite': row['boite'], 'compte': row['compte'], 'etat': row['etat'], 'libelle': ETATS.get(row['etat'], row['etat']),
            'capacites': capacites(row), 'mode': row['mode'], 'version': row['version'], 'erreur': row['erreur'], 'maj': row['maj']}


def _preparer(desk, adresse, par, cid):
    row = connexion(desk, adresse)
    maintenant = _iso()
    if row is None:
        ident = 'mm-' + uuid.uuid4().hex
        desk.db.execute('INSERT INTO messagerie56120_connexions(id, boite, par, etat, client, cree, maj) VALUES(?,?,?,?,?,?,?)',
                        (ident, adresse, str(par), 'en_attente', cid, maintenant, maintenant))
        desk.db.commit()
        return lire(desk, ident)
    if row['etat'] == 'deconnectee':
        desk.db.execute("UPDATE messagerie56120_connexions SET etat='en_attente', erreur='', version=version+1, maj=? WHERE id=?", (maintenant, row['id']))
        desk.db.commit()
        return lire(desk, row['id'])
    return row


def _nouvelle_tentative(desk, row, ident):
    """``ident`` devient la tentative courante AVANT tout appel à Microsoft ; les précédentes sont annulées dans la même transaction."""
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        cur = desk.db.execute('UPDATE messagerie56120_connexions SET tentative=?, maj=? WHERE id=? AND generation=?', (ident, _iso(), row['id'], row['generation']))
        if not cur.rowcount:
            raise Stop('messagerie56120_connexion_modifiee')
        anciennes = [r['id'] for r in desk.db.execute("SELECT id FROM messagerie56120_tentatives WHERE connexion_id=? AND etat='en_attente'", (row['id'],))]
        desk.db.execute("UPDATE messagerie56120_tentatives SET etat='annule', maj=? WHERE connexion_id=? AND etat='en_attente'", (_iso(), row['id']))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    _effacer(desk, row['id'], tuple(p + a for a in anciennes for p in ('pkce-', 'appareil-')))
    return lire(desk, row['id'])


def _exiger_boite(desk):
    adresse = boite(desk.c)
    if not adresse:
        raise Stop('messagerie56120_boite_absente')
    return adresse


def _capacites_demandees(desk, capacites_voulues):
    caps = sorted(set(capacites_voulues or ()) or set(capacites_reglees(desk.c)))
    portees(caps)                                     # garde-fou sur la demande elle-même (capacité inconnue, portée interdite)
    return caps


def demarrer_pkce(desk, par, capacites_voulues, port):
    """Poste : adresse de la page Microsoft (code d'autorisation + PKCE S256) pour la boîte réglée ; ``port`` : écoute locale ouverte."""
    from .adaptateurs5652 import pkce_pair
    cid = ms._exiger_client(desk)
    adresse = _exiger_boite(desk)
    caps = _capacites_demandees(desk, capacites_voulues)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        raise Stop('messagerie56120_port_local_indisponible')
    row = _preparer(desk, adresse, par, cid)
    ident = 'pk-' + uuid.uuid4().hex
    row = _nouvelle_tentative(desk, row, ident)
    verificateur, defi = pkce_pair()
    etat = secrets.token_urlsafe(32)
    redirect = 'http://localhost:%d%s' % (port, ms.CHEMIN_RETOUR)
    t = ms.HORLOGE()
    ms._ecrire(_vault(desk, row['id'], 'pkce-' + ident), verificateur)
    desk.db.execute('INSERT INTO messagerie56120_tentatives(id, connexion_id, par, mode, etat_hash, capacites, redirect, client, generation, expire, cree, maj) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (ident, row['id'], str(par), 'pkce', _hache(etat), ' '.join(caps), redirect, cid, row['generation'],
                                                       t + DUREE_ETAT, _iso(), _iso()))
    desk.db.commit()
    requete = {'client_id': cid, 'response_type': 'code', 'redirect_uri': redirect, 'response_mode': 'query', 'scope': portees(caps), 'state': etat,
               'code_challenge': defi, 'code_challenge_method': 'S256', 'prompt': 'select_account', 'login_hint': adresse}
    desk.audit('messagerie56120_depart', {'mode': 'pkce', 'capacites': caps})
    return {'mode': 'pkce', 'url': ms._point('authorize') + '?' + urlencode(requete), 'expire_secondes': DUREE_ETAT, 'boite': adresse}


def _consommer(desk, etat):
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        row = desk.db.execute("SELECT * FROM messagerie56120_tentatives WHERE etat_hash=? AND mode='pkce'", (_hache(etat),)).fetchone()
        if row is None or row['etat'] != 'en_attente':
            desk.db.rollback()
            return None
        desk.db.execute("UPDATE messagerie56120_tentatives SET etat='utilise', maj=? WHERE id=? AND etat='en_attente'", (_iso(), row['id']))
        desk.db.commit()
        return dict(row)
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise


def terminer_pkce(desk, args):
    """Retour de Microsoft sur l'écoute locale du poste. Rend la vue de la connexion ; lève une erreur nommée sans rien activer sinon."""
    etat, code = str(args.get('state') or ''), str(args.get('code') or '')
    if not etat or len(etat) > 200 or len(code) > 4000:
        raise Stop('messagerie56120_etat_invalide')
    demande = _consommer(desk, etat)                  # avant tout autre contrôle : un rejeu trouve la tentative déjà utilisée
    if demande is None:
        raise Stop('messagerie56120_etat_invalide')
    verificateur = ms._lire(_vault(desk, demande['connexion_id'], 'pkce-' + demande['id']))
    _effacer(desk, demande['connexion_id'], ('pkce-' + demande['id'],))
    if demande['expire'] < ms.HORLOGE():
        raise Stop('messagerie56120_etat_expire')
    if args.get('error'):
        desk.audit('messagerie56120_refus', {'mode': 'pkce'})
        raise Stop('messagerie56120_autorisation_refusee')
    if not code or not verificateur:
        raise Stop('messagerie56120_etat_invalide')
    cid = ms._exiger_client(desk)
    if cid != demande['client']:
        raise Stop('messagerie56120_connexion_modifiee')
    jeton = _echanger(ms._point('token'), {'client_id': cid, 'grant_type': 'authorization_code', 'code': code, 'redirect_uri': demande['redirect'],
                                           'code_verifier': verificateur, 'scope': portees(demande['capacites'].split())})
    return _finaliser(desk, demande, jeton, 'pkce')


def _echanger(url, champs):
    """Appel au point de jeton de Microsoft (transport et garde-fous de ``microsoft56103``) ; codes d'erreur propres à ce module."""
    try:
        return ms._formulaire(url, champs)
    except ms.ErreurMicrosoft as erreur:
        if erreur.oauth in ('invalid_grant', 'interaction_required', 'consent_required'):
            raise ms.ErreurMicrosoft('messagerie56120_reconnexion_requise', erreur.statut, erreur.attente, erreur.oauth) from None
        raise


def ecouter(desk):
    """Poste : écoute ponctuelle du retour de Microsoft, traitée par ce module (et non par la connexion Graph)."""
    config = desk.c

    def traiter(args):
        from .desk import Desk
        d = Desk(config)
        try:
            out = terminer_pkce(d, args)
            return 'Messagerie Microsoft reliée', 'Boîte : %s.' % out['connexion']['boite'], True
        except Stop as ex:
            code = str(ex).split(':')[0]
            return 'Connexion non aboutie', MESSAGES.get(code, 'Connexion Microsoft impossible.'), code != 'messagerie56120_etat_invalide'
        finally:
            d.db.close()
    return ms.ecouter_retour(config, traiter=traiter)


# ------------------------------------------------------------------------------------------------ serveur : code d'appareil (secours)
def demarrer_appareil(desk, par, capacites_voulues):
    cid = ms._exiger_client(desk)
    adresse = _exiger_boite(desk)
    caps = _capacites_demandees(desk, capacites_voulues)
    row = _preparer(desk, adresse, par, cid)
    ident = 'ap-' + uuid.uuid4().hex
    row = _nouvelle_tentative(desk, row, ident)
    try:
        out = _echanger(ms._point('devicecode'), {'client_id': cid, 'scope': portees(caps)})
    except ms.ErreurMicrosoft as erreur:
        if erreur.oauth in ('unauthorized_client', 'invalid_client'):
            raise Stop('messagerie56120_flux_public_refuse') from None
        raise
    code_appareil, code_utilisateur = str(out.get('device_code') or ''), str(out.get('user_code') or '')
    lien = str(out.get('verification_uri') or ms.DEVICELOGIN)
    if not code_appareil or not re.fullmatch(r'[A-Za-z0-9-]{4,32}', code_utilisateur) or not lien.startswith('https://'):
        raise Stop('messagerie56120_reponse_invalide')
    intervalle = min(ms.INTERVALLE_MAX, max(ms.INTERVALLE_MIN, int(out.get('interval') or ms.INTERVALLE_MIN)))
    duree = max(60, min(1800, int(out.get('expires_in') or 900)))
    t = ms.HORLOGE()
    ms._ecrire(_vault(desk, row['id'], 'appareil-' + ident), code_appareil)
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        courante = desk.db.execute('SELECT generation, tentative FROM messagerie56120_connexions WHERE id=?', (row['id'],)).fetchone()
        if courante is None or courante['generation'] != row['generation'] or courante['tentative'] != ident:
            raise Stop('messagerie56120_tentative_remplacee')
        desk.db.execute('INSERT INTO messagerie56120_tentatives(id, connexion_id, par, mode, capacites, client, generation, code_utilisateur, adresse, '
                        'intervalle, prochain, expire, cree, maj) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (ident, row['id'], str(par), 'appareil', ' '.join(caps), cid, row['generation'], code_utilisateur, lien[:200], intervalle,
                         t + intervalle, t + duree, _iso(), _iso()))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        _effacer(desk, row['id'], ('appareil-' + ident,))
        raise
    desk.audit('messagerie56120_depart', {'mode': 'appareil', 'capacites': caps})
    return {'mode': 'appareil', 'flux': ident, 'code': code_utilisateur, 'adresse': lien, 'intervalle': intervalle, 'expire_secondes': duree, 'boite': adresse}


FIN = {'accepte': 'Messagerie Microsoft reliée.', 'refuse': MESSAGES['messagerie56120_appareil_refuse'], 'expire': MESSAGES['messagerie56120_appareil_expire'],
       'annule': MESSAGES['messagerie56120_appareil_annule']}


def _fin_tentative(desk, flux, etat, erreur=''):
    cur = desk.db.execute("UPDATE messagerie56120_tentatives SET etat=?, erreur=?, maj=? WHERE id=? AND etat='en_attente'", (etat, erreur[:60], _iso(), flux['id']))
    desk.db.commit()
    _effacer(desk, flux['connexion_id'], ('appareil-' + flux['id'],))
    return bool(cur.rowcount)


def _etat_rendu(desk, flux_id):
    row = desk.db.execute('SELECT etat, intervalle, prochain, erreur FROM messagerie56120_tentatives WHERE id=?', (flux_id,)).fetchone()
    if row is None:
        raise Stop('messagerie56120_appareil_inconnu')
    if row['etat'] == 'en_attente':
        return {'etat': 'en_attente', 'message': MESSAGES['messagerie56120_appareil_attente'], 'intervalle': row['intervalle'],
                'attendre': round(max(0, row['prochain'] - ms.HORLOGE()), 1)}
    texte = FIN.get(row['etat']) or MESSAGES.get(row['erreur']) or 'Connexion Microsoft impossible.'
    return {'etat': row['etat'], 'message': texte, 'intervalle': row['intervalle']}


def sonder_appareil(desk, flux_id):
    """Un tour d'attente du code d'appareil, au plus une fois par intervalle (tour réservé par mise à jour conditionnelle)."""
    row = desk.db.execute("SELECT * FROM messagerie56120_tentatives WHERE id=? AND mode='appareil'", (str(flux_id or ''),)).fetchone()
    if not row:
        raise Stop('messagerie56120_appareil_inconnu')
    flux = dict(row)
    if flux['etat'] != 'en_attente':
        return _etat_rendu(desk, flux['id'])
    t = ms.HORLOGE()
    if t >= flux['expire']:
        _fin_tentative(desk, flux, 'expire')
        return _etat_rendu(desk, flux['id'])
    if t < flux['prochain']:
        return _etat_rendu(desk, flux['id'])
    code_appareil = ms._lire(_vault(desk, flux['connexion_id'], 'appareil-' + flux['id']))
    if not code_appareil:
        _fin_tentative(desk, flux, 'erreur', 'code_absent')
        return _etat_rendu(desk, flux['id'])
    cur = desk.db.execute("UPDATE messagerie56120_tentatives SET prochain=?, maj=? WHERE id=? AND etat='en_attente' AND prochain=?",
                          (t + flux['intervalle'], _iso(), flux['id'], flux['prochain']))
    desk.db.commit()
    if not cur.rowcount:
        return _etat_rendu(desk, flux['id'])
    try:
        jeton = ms._formulaire(ms._point('token'), {'grant_type': 'urn:ietf:params:oauth:grant-type:device_code', 'client_id': flux['client'],
                                                    'device_code': code_appareil})
    except ms.ErreurMicrosoft as erreur:
        if erreur.oauth == 'authorization_pending':
            return _etat_rendu(desk, flux['id'])
        if erreur.oauth == 'slow_down':
            nouvel = min(ms.INTERVALLE_MAX, flux['intervalle'] + 5)
            desk.db.execute("UPDATE messagerie56120_tentatives SET intervalle=?, prochain=?, maj=? WHERE id=? AND etat='en_attente'", (nouvel, t + nouvel, _iso(), flux['id']))
            desk.db.commit()
            return _etat_rendu(desk, flux['id'])
        fin = {'authorization_declined': 'refuse', 'expired_token': 'expire'}.get(erreur.oauth)
        if fin:
            _fin_tentative(desk, flux, fin)
            return _etat_rendu(desk, flux['id'])
        if erreur.statut >= 500 or erreur.statut == 429:
            return {**_etat_rendu(desk, flux['id']), 'message': 'Microsoft est momentanément indisponible ; nouvel essai bientôt.'}
        _fin_tentative(desk, flux, 'erreur', erreur.oauth or 'erreur')
        return _etat_rendu(desk, flux['id'])
    try:
        out = _finaliser(desk, flux, jeton, 'appareil')
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        _fin_tentative(desk, flux, 'annule' if code in ('messagerie56120_tentative_remplacee', 'messagerie56120_connexion_modifiee') else 'erreur', code)
        if code in ('messagerie56120_tentative_remplacee', 'messagerie56120_connexion_modifiee'):
            return _etat_rendu(desk, flux['id'])
        raise
    _effacer(desk, flux['connexion_id'], ('appareil-' + flux['id'],))
    return {'etat': 'accepte', 'message': 'Messagerie Microsoft reliée : %s.' % out['connexion']['boite'], 'connexion': out['connexion']}


# ------------------------------------------------------------------------------------------------ fin commune : identité, portées, jetons
def identite(jeton_id):
    """(compte, identifiant) lus dans le jeton d'identité OpenID reçu directement du point de jeton de Microsoft (TLS) : ``preferred_username``
    (ou ``email``) et ``oid`` (ou ``sub``). Sert à refuser un autre compte que celui de la boîte ; Exchange revérifie à chaque connexion."""
    try:
        charge = str(jeton_id or '').split('.')[1]
        donnees = json.loads(base64.urlsafe_b64decode(charge + '=' * (-len(charge) % 4)).decode('utf-8'))
    except (IndexError, ValueError, UnicodeError):
        raise Stop('messagerie56120_identite_illisible') from None
    if not isinstance(donnees, dict):
        raise Stop('messagerie56120_identite_illisible')
    comptes = [str(donnees.get(k) or '').strip().lower() for k in ('preferred_username', 'email', 'upn')]
    comptes = [x for x in comptes if re.fullmatch(r'[^@\s]+@[^@\s]+', x)]
    ident = str(donnees.get('oid') or donnees.get('sub') or '').strip()
    if not comptes or not ident:
        raise Stop('messagerie56120_identite_illisible')
    return comptes, ident


def _finaliser(desk, tentative, jeton, mode):
    """Enregistre la connexion dans UNE transaction : génération, tentative courante, échéance, identité (compte de la boîte), portées."""
    acces = str(jeton.get('access_token') or '')
    if not acces or str(jeton.get('token_type') or 'Bearer').lower() != 'bearer':
        raise Stop('messagerie56120_autorisation_refusee')
    try:
        utiles = _controler_accordees(jeton.get('scope'))
    except Stop:
        desk.audit('messagerie56120_portee_interdite', {'mode': mode})
        raise
    voulues = [c for c in str(tentative['capacites']).split() if c in CAPACITES]
    utiles = [c for c in utiles if c in voulues] or utiles
    if not utiles:
        raise Stop('messagerie56120_aucune_capacite_accordee')
    comptes, compte_id = identite(jeton.get('id_token'))
    renouvellement = str(jeton.get('refresh_token') or '')
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        row = desk.db.execute('SELECT * FROM messagerie56120_connexions WHERE id=?', (tentative['connexion_id'],)).fetchone()
        if row is None or row['generation'] != tentative['generation']:
            raise Stop('messagerie56120_connexion_modifiee')
        if row['tentative'] != tentative['id']:
            raise Stop('messagerie56120_tentative_remplacee')
        if mode == 'appareil':
            f = desk.db.execute('SELECT etat, expire FROM messagerie56120_tentatives WHERE id=?', (tentative['id'],)).fetchone()
            if f is None or f['etat'] != 'en_attente':
                raise Stop('messagerie56120_tentative_remplacee')
            if f['expire'] <= ms.HORLOGE():
                raise Stop('messagerie56120_appareil_expire')
        elif tentative['expire'] < ms.HORLOGE():
            raise Stop('messagerie56120_etat_expire')
        if row['boite'] not in comptes:
            raise Stop('messagerie56120_compte_different')       # le compte relié doit être celui de la boîte réglée
        if row['compte_id'] and row['compte_id'] != compte_id:
            raise Stop('messagerie56120_compte_different')
        if not renouvellement and not _vault(desk, row['id'], 'refresh').is_file():
            raise Stop('messagerie56120_jeton_renouvellement_absent')
        portees_txt = ' '.join(p for c in sorted(utiles) for p in CAPACITES[c])
        cur = desk.db.execute("UPDATE messagerie56120_connexions SET compte=?, compte_id=?, etat='active', portees=?, mode=?, client=?, par=?, "
                              "jeton_version=jeton_version+1, expire=?, bail=0, erreur='', tentative='', version=version+1, maj=? "
                              "WHERE id=? AND generation=? AND tentative=?",
                              (row['boite'], compte_id, portees_txt, mode, tentative['client'], tentative['par'],
                               ms.HORLOGE() + max(60, int(jeton.get('expires_in') or 3600)) - MARGE, _iso(), row['id'], row['generation'], tentative['id']))
        if not cur.rowcount:
            raise Stop('messagerie56120_connexion_modifiee')
        if mode == 'appareil':
            desk.db.execute("UPDATE messagerie56120_tentatives SET etat='accepte', erreur='', maj=? WHERE id=?", (_iso(), tentative['id']))
        ms._ecrire(_vault(desk, row['id'], 'access'), acces)
        if renouvellement:
            ms._ecrire(_vault(desk, row['id'], 'refresh'), renouvellement)
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    nouvelle = lire(desk, tentative['connexion_id'])
    desk.audit('messagerie56120_connecte', {'mode': mode, 'capacites': capacites(nouvelle)})
    return {'connexion': vue(nouvelle), 'capacites': capacites(nouvelle)}


# ------------------------------------------------------------------------------------------------ jeton d'accès et renouvellement
def _verrou(conn_id):
    with _VERROU:
        if len(_VERROUS) > 256:
            _VERROUS.clear()
        return _VERROUS.setdefault(conn_id, threading.Lock())


def _marquer_a_reconnecter(desk, row, cause):
    desk.db.execute("UPDATE messagerie56120_connexions SET etat='a_reconnecter', erreur=?, expire=0, bail=0, version=version+1, maj=? "
                    "WHERE id=? AND generation=? AND etat='active'", (cause[:40], _iso(), row['id'], row['generation']))
    desk.db.commit()
    _effacer(desk, row['id'], ('access',))
    desk.audit('messagerie56120_a_reconnecter', {'cause': cause[:40]})


def jeton(desk, conn_id, capacite='', forcer=False):
    """Jeton d'accès Exchange valable au moins 30 s de plus (renouvelé sinon). ``capacite`` : ``lecture`` ou ``envoi`` exigée."""
    row = lire(desk, conn_id)
    if row['etat'] == 'a_reconnecter':
        raise Stop('messagerie56120_reconnexion_requise')
    if row['etat'] != 'active':
        raise Stop('messagerie56120_non_connecte')
    if capacite and capacite not in capacites(row):
        raise Stop('messagerie56120_capacite_non_accordee')
    if not forcer and row['expire'] > ms.HORLOGE() + 30:
        acces = ms._lire(_vault(desk, row['id'], 'access'))
        if acces:
            return acces
    with _verrou(row['id']):
        frais = lire(desk, conn_id)
        if frais['etat'] != 'active' or frais['generation'] != row['generation']:
            raise Stop('messagerie56120_reconnexion_requise' if frais['etat'] == 'a_reconnecter' else 'messagerie56120_non_connecte')
        if frais['jeton_version'] != row['jeton_version'] and frais['expire'] > ms.HORLOGE() + 30:
            return ms._lire(_vault(desk, row['id'], 'access'))
        return _renouveler(desk, frais)


def _renouveler(desk, row):
    t = ms.HORLOGE()
    cur = desk.db.execute('UPDATE messagerie56120_connexions SET bail=? WHERE id=? AND generation=? AND bail<?', (t + BAIL, row['id'], row['generation'], t))
    desk.db.commit()
    if not cur.rowcount:
        for _ in range(20):
            time.sleep(0.25)
            frais = lire(desk, row['id'])
            if frais['jeton_version'] != row['jeton_version'] and frais['etat'] == 'active':
                return ms._lire(_vault(desk, row['id'], 'access'))
            if frais['etat'] != 'active':
                break
        raise Stop('messagerie56120_renouvellement_en_cours')
    try:
        renouvellement = ms._lire(_vault(desk, row['id'], 'refresh'))
        if not renouvellement:
            _marquer_a_reconnecter(desk, row, 'jeton_absent')
            raise Stop('messagerie56120_reconnexion_requise')
        try:
            neuf = _echanger(ms._point('token'), {'client_id': row['client'], 'grant_type': 'refresh_token', 'refresh_token': renouvellement,
                                                  'scope': portees_renouvellement(capacites(row))})
        except ms.ErreurMicrosoft as erreur:
            if erreur.oauth in ('invalid_grant', 'interaction_required', 'consent_required'):
                _marquer_a_reconnecter(desk, row, erreur.oauth)
                raise Stop('messagerie56120_reconnexion_requise') from None
            raise Stop('messagerie56120_serveur_injoignable' if erreur.statut >= 500 or erreur.statut in (0, 429) else 'messagerie56120_reponse_invalide') from None
        acces = str(neuf.get('access_token') or '')
        if not acces:
            raise Stop('messagerie56120_reponse_invalide')
        try:
            _controler_accordees(neuf.get('scope'))
        except Stop:
            _marquer_a_reconnecter(desk, row, 'portee_interdite')
            raise
        desk.db.execute('BEGIN IMMEDIATE')
        try:
            cur = desk.db.execute("UPDATE messagerie56120_connexions SET jeton_version=jeton_version+1, expire=?, bail=0, maj=? WHERE id=? AND generation=? AND etat='active'",
                                  (ms.HORLOGE() + max(60, int(neuf.get('expires_in') or 3600)) - MARGE, _iso(), row['id'], row['generation']))
            if not cur.rowcount:
                raise Stop('messagerie56120_non_connecte')
            ms._ecrire(_vault(desk, row['id'], 'access'), acces)
            if neuf.get('refresh_token'):
                ms._ecrire(_vault(desk, row['id'], 'refresh'), str(neuf['refresh_token']))
            desk.db.commit()
        except BaseException:
            if desk.db.in_transaction:
                desk.db.rollback()
            raise
        return acces
    finally:
        desk.db.execute('UPDATE messagerie56120_connexions SET bail=0 WHERE id=? AND bail>0', (row['id'],))
        desk.db.commit()


def deconnecter(desk, adresse=None):
    """Arrête tout usage (nouvelle génération), efface les jetons locaux et les codes en attente ; repasse le cabinet au mot de passe n'est
    PAS fait ici (réglage distinct). Microsoft ne révoque pas un jeton délégué isolé : l'interface indique où retirer le consentement."""
    row = connexion(desk, adresse or boite(desk.c))
    if not row:
        raise Stop('messagerie56120_non_connecte')
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        desk.db.execute("UPDATE messagerie56120_connexions SET etat='deconnectee', portees='', expire=0, bail=0, generation=generation+1, erreur='', "
                        "compte='', compte_id='', tentative='', version=version+1, maj=? WHERE id=?", (_iso(), row['id']))
        flux = [r['id'] for r in desk.db.execute("SELECT id FROM messagerie56120_tentatives WHERE connexion_id=? AND etat='en_attente'", (row['id'],))]
        desk.db.execute("UPDATE messagerie56120_tentatives SET etat='annule', maj=? WHERE connexion_id=? AND etat='en_attente'", (_iso(), row['id']))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    _effacer(desk, row['id'], ('access', 'refresh') + tuple(p + f for f in flux for p in ('pkce-', 'appareil-')))
    desk.audit('messagerie56120_deconnecte', {})
    return {'connexion': vue(lire(desk, row['id'])),
            'message': 'Messagerie Microsoft déconnectée : les jetons ont été effacés de cette installation. Pour retirer aussi l’autorisation chez '
                       'Microsoft : https://myapps.microsoft.com (compte professionnel) ou https://account.live.com/consent/Manage (compte personnel).'}


# ------------------------------------------------------------------------------------------------ XOAUTH2 (IMAP et SMTP)
def sasl_xoauth2(utilisateur, acces):
    """Chaîne SASL XOAUTH2 (avant base64) : ``user=<boîte>^Aauth=Bearer <jeton>^A^A`` ; ``imaplib`` et ``smtplib`` l'encodent."""
    utilisateur, acces = str(utilisateur or ''), str(acces or '')
    if not utilisateur or not acces or any(ch in utilisateur + acces for ch in '\x01\r\n\x00 '):
        raise Stop('messagerie56120_reponse_invalide')
    return 'user=%s\x01auth=Bearer %s\x01\x01' % (utilisateur, acces)


class _Reponse:
    """Réponse SASL : la chaîne au premier tour ; une réponse vide si le serveur renvoie un défi d'erreur (XOAUTH2, RFC 7628 § 3.2.3)."""

    def __init__(self, chaine, octets):
        self.chaine, self.octets, self.tours = chaine, octets, 0

    def __call__(self, defi=None):
        self.tours += 1
        valeur = self.chaine if self.tours == 1 else ''
        return valeur.encode('ascii') if self.octets else valeur


def _bureau_de(cfg):
    etat = str((cfg or {}).get('_state_dir') or '')
    if not etat or not Path(etat).is_dir():
        raise Stop('messagerie56120_non_connecte')
    return _Bureau(etat)


def _jeton_pour(cfg, capacite, forcer=False):
    """Jeton Exchange de la boîte de ``cfg`` (section ``mail`` ou ``smtp`` munie de ``_state_dir``). Lève ``Stop`` (« À reconnecter »…)."""
    from .common import release_before_network
    release_before_network('microsoft')
    adresse = str(cfg.get('_boite') or cfg.get('username') or '').strip().lower()
    bureau = _bureau_de(cfg)
    try:
        row = connexion(bureau, adresse)
        if not row or row['etat'] in ('deconnectee', 'en_attente'):
            raise Stop('messagerie56120_non_connecte')
        return adresse, jeton(bureau, row['id'], capacite, forcer=forcer)
    finally:
        bureau.fermer()


def authentifier_imap(conn, cfg):
    """IMAP ``AUTHENTICATE XOAUTH2`` (jamais LOGIN) : serveur de Microsoft seulement ; un refus est réessayé une fois avec un jeton neuf."""
    import imaplib
    if not hote_microsoft_imap(cfg.get('host')):
        raise Stop('messagerie56120_hote_non_microsoft')
    for essai in (0, 1):
        adresse, acces = _jeton_pour(cfg, 'lecture', forcer=bool(essai))
        try:
            conn.authenticate('XOAUTH2', _Reponse(sasl_xoauth2(adresse, acces), True))
            return
        except imaplib.IMAP4.abort:
            raise Stop('messagerie56120_serveur_injoignable') from None
        except imaplib.IMAP4.error:
            if essai:
                raise Stop('messagerie56120_imap_refuse') from None
        except OSError:
            raise Stop('messagerie56120_serveur_injoignable') from None


def jeton_smtp(smtp_cfg):
    """Avant toute connexion d'envoi : contrôle du serveur et jeton prêt (sinon ``Stop`` : rien n'est tenté)."""
    if not hote_microsoft_smtp(smtp_cfg.get('host')):
        raise Stop('messagerie56120_hote_non_microsoft')
    return _jeton_pour(smtp_cfg, 'envoi')


def authentifier_smtp(client, smtp_cfg, prepare=None):
    """SMTP ``AUTH XOAUTH2`` sur une connexion déjà chiffrée (STARTTLS fait) ; un refus est réessayé une fois avec un jeton neuf, puis
    ``Stop`` : aucun message n'a été transmis. ``prepare`` : (adresse, jeton) déjà obtenus par ``jeton_smtp``."""
    import smtplib
    adresse, acces = prepare or jeton_smtp(smtp_cfg)
    client.ehlo_or_helo_if_needed()
    if client.has_extn('auth') and 'XOAUTH2' not in str(client.esmtp_features.get('auth', '')).upper().split():
        raise Stop('messagerie56120_smtp_xoauth2_absent')
    for essai in (0, 1):
        if essai:
            adresse, acces = _jeton_pour(smtp_cfg, 'envoi', forcer=True)
        try:
            client.auth('XOAUTH2', _Reponse(sasl_xoauth2(adresse, acces), False), initial_response_ok=True)
            return
        except smtplib.SMTPAuthenticationError as erreur:
            texte = (erreur.smtp_error or b'').decode('utf-8', 'replace') if isinstance(erreur.smtp_error, bytes) else str(erreur.smtp_error or '')
            if '5.7.139' in texte or 'smtpclientauthentication is disabled' in texte.lower():
                raise Stop('messagerie56120_smtp_auth_desactive') from None
            if essai:
                raise Stop('messagerie56120_smtp_refuse') from None
        except smtplib.SMTPNotSupportedError:
            raise Stop('messagerie56120_smtp_xoauth2_absent') from None


# ------------------------------------------------------------------------------------------------ tests depuis Paramètres (aucun message envoyé)
def _config_mail(desk):
    mail = dict((desk.c or {}).get('mail') or {})
    mail['_state_dir'] = desk.c['state_dir']
    mail['authentification'] = 'microsoft'
    return mail


def tester_lecture(desk):
    """Connexion IMAP + AUTHENTICATE XOAUTH2 + liste des dossiers ; aucune écriture dans la boîte."""
    from .mailbox import Mailbox
    mail = _config_mail(desk)
    if mail.get('enabled', True) is False:
        raise Stop('messagerie56120_lecture_non_reglee')
    if not hote_microsoft_imap(mail.get('host')):
        raise Stop('messagerie56120_hote_non_microsoft')
    box = Mailbox(mail)
    try:
        statut, dossiers = box.conn.list()
    finally:
        box.close()
    return {'ok': statut == 'OK', 'dossiers': len(dossiers or ()), 'message': 'Lecture par Microsoft réussie : %d dossiers visibles ; rien n’a été modifié.' % len(dossiers or ())}


def tester_envoi(desk):
    """Connexion SMTP (STARTTLS) + AUTH XOAUTH2, puis fin de session : ni MAIL, ni RCPT, ni DATA — aucun message n'est envoyé."""
    import smtplib
    import ssl
    mail = (desk.c or {}).get('mail') or {}
    smtp = _smtp_section(desk.c)
    if not smtp.get('host'):
        raise Stop('messagerie56120_envoi_non_regle')
    securite = str(smtp.get('security') or 'starttls')
    smtp = {**smtp, 'security': securite, 'port': smtp.get('port') or (587 if securite == 'starttls' else 465),
            'username': smtp.get('username') or mail.get('username', ''), 'authentification': 'microsoft',
            '_state_dir': str(desk.c['state_dir']), '_boite': boite(desk.c)}
    prepare = jeton_smtp(smtp)
    from .common import release_before_network
    release_before_network('smtp')
    fabrique = FABRIQUE_SMTP
    try:
        if fabrique is not None:
            client = fabrique(smtp)
        elif smtp['security'] == 'ssl':
            client = smtplib.SMTP_SSL(smtp['host'], int(smtp['port']), timeout=20, context=ssl.create_default_context())
        else:
            client = smtplib.SMTP(smtp['host'], int(smtp['port']), timeout=20)
        try:
            if fabrique is None and smtp['security'] == 'starttls':
                client.starttls(context=ssl.create_default_context())
                client.ehlo()
            authentifier_smtp(client, smtp, prepare)
        finally:
            try:
                client.quit()
            except (smtplib.SMTPException, OSError):
                pass
    except (smtplib.SMTPException, OSError):
        raise Stop('messagerie56120_serveur_injoignable') from None
    return {'ok': True, 'messages_envoyes': 0, 'message': 'Envoi par Microsoft prêt : connexion et authentification réussies ; aucun message n’a été envoyé.'}


def etat(desk):
    """Vue sans secret (aucun appel à Microsoft, aucune écriture) : boîte, mode, connexion, code d'appareil en attente, avertissements."""
    adresse = boite(desk.c)
    row = connexion(desk, adresse) if adresse else None
    flux = None
    if row:
        r = desk.db.execute("SELECT id, code_utilisateur, adresse, intervalle, expire FROM messagerie56120_tentatives WHERE connexion_id=? AND mode='appareil' "
                            "AND etat='en_attente' ORDER BY cree DESC LIMIT 1", (row['id'],)).fetchone()
        if r and r['expire'] > ms.HORLOGE():
            flux = {'flux': r['id'], 'code': r['code_utilisateur'], 'adresse': r['adresse'], 'intervalle': r['intervalle']}
    return {'disponible': ms.disponible(desk), 'boite': adresse, 'authentification': mode_auth((desk.c or {}).get('mail')),
            'capacites_reglees': capacites_reglees(desk.c), 'connexion': vue(row), 'flux': flux, 'avertissements': avertissements(desk.c)}


def pret_pour_microsoft(desk):
    """Le mode ``microsoft`` peut-il être choisi ? Connexion active pour la boîte réglée, avec chaque capacité utile aux réglages."""
    out = etat(desk)
    c = out['connexion']
    return c['etat'] == 'active' and bool(out['capacites_reglees']) and all(x in c['capacites'] for x in out['capacites_reglees'])

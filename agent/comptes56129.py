"""5.6.129 (lot B, étape 1) : comptes de messagerie — registre des comptes et migration du compte historique.

Ordre du dossier technique retenu par l'avocat : 1. profil et migration (ici) ; 2. comptes et synchronisation ; 3. envoi depuis le compte
qui a reçu ; 4. interface ; 5. règles, chiffrement et IA par compte ; 6. recette de bout en bout.

**Façade, pas de second moteur.** Le compte historique reste décrit par ``config['mail']``, lu tel quel par les modules existants ; le
registre ne fait que l'inscrire, sous **exactement** son identifiant actuel (``messages5697.compte_de`` : ``utilisateur@hôte``). Cet
identifiant entre dans la clé de chaque message (``Mail.key``) et dans une vingtaine de tables : le changer rendrait orphelins les
archives, les états et les tables de la 5.6.127. La migration n'écrit donc QUE dans les tables du registre ; aucune ligne existante n'est
modifiée, ce que prouve l'inventaire (nombre de lignes et empreinte de chaque table de messagerie) relevé avant et après, dans la même
transaction.

Trois gestes, réservés à l'administrateur :
- **essai à blanc** : ce que la migration ferait (compte, identités, préférences) et l'inventaire, sans aucune écriture (pas même une table) ;
- **migration** : copie de sécurité de la base (vérifiée, nom unique), puis inscription transactionnelle ; inventaire différent → annulation ;
- **retour arrière** : le registre est vidé (le compte historique continue de fonctionner comme en 5.6.128, rien d'autre n'est touché) ;
  refusé tant qu'un compte ajouté existe. Après un retour arrière, aucune migration automatique : seul un nouveau geste la relance.

Identités : l'adresse d'expédition du compte (nom affiché, signature) est l'identité par défaut ; les autres adresses du cabinet
(``own_addresses``) sont inscrites comme alias **à confirmer**, jamais utilisés pour envoyer tant que l'avocat ne les a pas confirmés.

Préférences de rédaction (dossier technique § 9 ; cahier B03) : deux booléens stricts PAR UTILISATEUR, ``new_fullscreen`` et
``reply_fullscreen`` (répondre, répondre à tous ; transférer suit la réponse). Valeur initiale : le comportement de la 5.6.127 (le plein
écran ne s'ouvrait que sur demande), donc ``False`` et ``False``. Agrandir ou réduire un brouillon ne change pas ces réglages.
"""
import hashlib
import json
import os
from pathlib import Path
import uuid

from .common import Stop

PREFIXE = 'm56129/comptes/'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS comptes56129(id TEXT PRIMARY KEY, libelle TEXT NOT NULL, adresse TEXT NOT NULL DEFAULT '',
  fournisseur TEXT NOT NULL DEFAULT 'imap', config TEXT, historique INTEGER NOT NULL DEFAULT 0, actif INTEGER NOT NULL DEFAULT 1,
  ia INTEGER NOT NULL DEFAULT 1, defaut INTEGER NOT NULL DEFAULT 0, ordre INTEGER NOT NULL DEFAULT 0, intervalle_minutes INTEGER NOT NULL DEFAULT 5,
  cree_le TEXT NOT NULL, modifie_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS identites56129(id TEXT PRIMARY KEY, compte TEXT NOT NULL REFERENCES comptes56129(id), adresse TEXT NOT NULL,
  nom TEXT NOT NULL DEFAULT '', reponse_a TEXT NOT NULL DEFAULT '', signature_texte TEXT NOT NULL DEFAULT '', signature_html TEXT NOT NULL DEFAULT '',
  defaut INTEGER NOT NULL DEFAULT 0, statut TEXT NOT NULL DEFAULT 'confirmee', origine TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL,
  UNIQUE(compte, adresse));
CREATE TABLE IF NOT EXISTS migration56129(id INTEGER PRIMARY KEY AUTOINCREMENT, le TEXT NOT NULL, par TEXT NOT NULL, action TEXT NOT NULL,
  compte TEXT NOT NULL DEFAULT '', copie TEXT NOT NULL DEFAULT '', inventaire TEXT NOT NULL DEFAULT '{}', resultat TEXT NOT NULL DEFAULT '');
'''
EXPORT = (('reglages', 'messagerie_comptes', 'comptes56129', 'desk.sqlite3', None),
          ('reglages', 'messagerie_identites', 'identites56129', 'desk.sqlite3', None),
          ('reglages', 'messagerie_migration', 'migration56129', 'desk.sqlite3', None))
ETAT = 'comptes56129:etat'                    # absent | migre | retour
PREFERENCES = 'comptes56129:redaction:'       # + utilisateur
PREFERENCES_DEFAUT = {'new_fullscreen': False, 'reply_fullscreen': False}
_ECHECS_AUTOMATIQUES = set()                  # installations dont la migration automatique a échoué dans ce processus
# Tables de messagerie dont l'inventaire prouve que la migration ne les touche pas (celles qui n'existent pas sont ignorées).
TABLES_MESSAGERIE = ('messages', 'mail_cursor490', 'message_dossier5697', 'envoi_file56106', 'envoi_recus56106', 'mailrules5632',
                     'mailrule_log5632', 'boite56106_operations', 'boite56106_epingles', 'boite56106_sous_dossiers', 'collecte_messages56109',
                     'collecte_brouillons56109', 'courriels5696_suivis', 'courriels5696_evenements', 'maildraft5613', 'dossier_outbox5697',
                     'sieve56127_absences', 'sieve56127_copies', 'smime56127_identites', 'smime56127_carnet', 'absence56127_envois',
                     'identity_aliases5689', 'mail_rules_v370', 'gmail5697_messages', 'messagerie56120_connexions', 'settings')
MESSAGES = {'role_insuffisant': 'Réservé à l’administrateur.', 'migration_incoherente': 'Les tables de messagerie auraient changé : migration annulée, rien n’a été écrit.',
            'sauvegarde_migration_invalide': 'La copie de sécurité a échoué au contrôle : migration annulée avant toute écriture.',
            'comptes_ajoutes': 'Retirez d’abord les comptes ajoutés : le retour arrière ne concerne que le compte historique.',
            'pas_de_migration': 'Aucune migration à défaire.', 'preference_invalide': 'Réglage invalide : oui ou non seulement.',
            'introuvable': 'Action inconnue.'}


# --------------------------------------------------------------------------------------------------------------------- outils
def ensure_schema(desk):
    desk.db.executescript(SCHEMA)


def _now(desk):
    return desk.now() if hasattr(desk, 'now') else ''


def _existe(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _reglage(db, cle, defaut=None):
    if not _existe(db, 'settings'):
        return defaut
    r = db.execute('SELECT value FROM settings WHERE key=?', (cle,)).fetchone()
    if not r:
        return defaut
    try:
        return json.loads(r[0])
    except (TypeError, ValueError):
        return defaut


def _ecrire_reglage(db, cle, valeur):
    db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (cle, json.dumps(valeur, ensure_ascii=False)))


def compte_historique(c):
    """Identifiant du compte historique : celui qui entre déjà dans la clé des messages (jamais recalculé autrement)."""
    from .messages5697 import compte_de
    return compte_de((c or {}).get('mail') or {})


def messagerie_active(c):
    mail = (c or {}).get('mail') or {}
    return mail.get('enabled', True) is not False and bool(mail.get('username')) and bool(mail.get('host'))


def inventaire(db):
    """{table: {lignes, empreinte}} des tables de messagerie présentes ; ``settings`` hors réglages du registre (ils changent par nature)."""
    out = {}
    for table in TABLES_MESSAGERIE:
        if not _existe(db, table):
            continue
        cols = [r[1] for r in db.execute('PRAGMA table_info("%s")' % table.replace('"', '""'))]
        ordre = ','.join('"%s"' % c.replace('"', '""') for c in cols)
        sql = 'SELECT %s FROM "%s"' % (ordre, table.replace('"', '""'))
        if table == 'settings':
            sql += " WHERE key NOT LIKE 'comptes56129:%'"
        h, n = hashlib.sha256(), 0
        for ligne in sorted(json.dumps(list(r), ensure_ascii=False, default=str) for r in db.execute(sql)):
            h.update(ligne.encode('utf-8'))
            h.update(b'\n')
            n += 1
        out[table] = {'lignes': n, 'empreinte': h.hexdigest()}
    return out


def _identites_prevues(c):
    mail = (c or {}).get('mail') or {}
    adresse = str(mail.get('from_address') or mail.get('username') or '').strip()
    out = []
    if adresse:
        out.append({'adresse': adresse, 'nom': str(mail.get('from_name') or ''), 'signature_texte': str(mail.get('signature') or ''),
                    'defaut': True, 'statut': 'confirmee', 'origine': 'adresse d’expédition du compte'})
    vues = {adresse.casefold()}
    for autre in mail.get('own_addresses') or []:
        autre = str(autre or '').strip()
        if autre and '@' in autre and autre.casefold() not in vues:
            vues.add(autre.casefold())
            out.append({'adresse': autre, 'nom': str(mail.get('from_name') or ''), 'signature_texte': '', 'defaut': False,
                        'statut': 'a_confirmer', 'origine': 'adresse du cabinet (à confirmer avant tout envoi)'})
    return out


# --------------------------------------------------------------------------------------------------------------------- migration
def etat(desk):
    return _reglage(desk.db, ETAT) or 'absent'


def plan(desk):
    """Essai à blanc : ce que la migration ferait, et l'inventaire actuel. AUCUNE écriture (pas même la création des tables)."""
    db = desk.db
    deja = _existe(db, 'comptes56129') and db.execute('SELECT 1 FROM comptes56129 WHERE historique=1').fetchone() is not None
    active = messagerie_active(desk.c)
    mail = desk.c.get('mail') or {}
    return {'etat': etat(desk), 'deja_migre': deja, 'messagerie_active': active,
            'compte': {'id': compte_historique(desk.c), 'libelle': str(mail.get('from_address') or mail.get('username') or 'Compte du cabinet'),
                       'adresse': str(mail.get('from_address') or mail.get('username') or '')} if active else None,
            'identites': _identites_prevues(desk.c) if active else [], 'preferences_initiales': dict(PREFERENCES_DEFAUT),
            'inventaire': inventaire(db), 'ecrit': 'rien (essai à blanc)'}


def _copie_de_securite(desk):
    from .sauvegarde5688 import copie_sqlite
    dossier = Path(desk.c['state_dir']) / 'comptes56129'
    dossier.mkdir(parents=True, exist_ok=True)
    copie = dossier / ('avant-migration-%s-%s.sqlite3' % (str(_now(desk))[:19].replace(':', '-'), uuid.uuid4().hex[:12]))
    try:
        if not copie_sqlite(Path(desk.c['state_dir']) / 'desk.sqlite3', copie):
            raise Stop('sauvegarde_migration_invalide')
        os.chmod(copie, 0o600)
    except (OSError, ValueError):
        raise Stop('sauvegarde_migration_invalide') from None
    return copie


def migrer(desk, par='cabinet', automatique=False):
    """Inscrit le compte historique et ses identités. Idempotent. ``automatique`` : jamais après un retour arrière."""
    db = desk.db
    if automatique and etat(desk) == 'retour':
        return {'etat': 'retour', 'message': 'Migration automatique suspendue après un retour arrière.'}
    if _existe(db, 'comptes56129') and db.execute('SELECT 1 FROM comptes56129 WHERE historique=1').fetchone():
        if etat(desk) != 'migre':
            _ecrire_reglage(db, ETAT, 'migre')
            db.commit()
        return {'etat': 'migre', 'deja': True, 'message': 'Compte historique déjà inscrit.'}
    if db.in_transaction:
        db.commit()
    ensure_schema(desk)              # executescript valide toute transaction ouverte : tables du registre créées AVANT le verrou
    active = messagerie_active(desk.c)
    compte = compte_historique(desk.c) if active else ''
    db.execute('BEGIN IMMEDIATE')    # aucune écriture concurrente entre la copie, l'inventaire et l'inscription
    try:
        copie = _copie_de_securite(desk) if active else None
        avant = inventaire(db)
        maintenant = _now(desk)
        if active:
            mail = desk.c.get('mail') or {}
            adresse = str(mail.get('from_address') or mail.get('username') or '')
            db.execute('INSERT INTO comptes56129(id, libelle, adresse, fournisseur, config, historique, actif, ia, defaut, ordre, intervalle_minutes, '
                       'cree_le, modifie_le) VALUES(?,?,?,?,NULL,1,1,1,1,0,?,?,?)',
                       (compte, adresse or 'Compte du cabinet', adresse,
                        'microsoft' if str(mail.get('authentification') or '').lower() == 'microsoft' else 'imap',
                        int(((desk.c.get('autonomy') or {}).get('mail_monitor_interval_minutes') or 5)), maintenant, maintenant))
            for i in _identites_prevues(desk.c):
                db.execute('INSERT INTO identites56129(id, compte, adresse, nom, signature_texte, defaut, statut, origine, cree_le) VALUES(?,?,?,?,?,?,?,?,?)',
                           (uuid.uuid4().hex, compte, i['adresse'], i['nom'], i['signature_texte'], int(i['defaut']), i['statut'], i['origine'], maintenant))
        apres = inventaire(db)
        if apres != avant:
            raise Stop('migration_incoherente')
        _ecrire_reglage(db, ETAT, 'migre')
        db.execute('INSERT INTO migration56129(le, par, action, compte, copie, inventaire, resultat) VALUES(?,?,?,?,?,?,?)',
                   (maintenant, str(par)[:80], 'migration_automatique' if automatique else 'migration', compte, copie.name if copie else '',
                    json.dumps(avant, ensure_ascii=False), 'inventaire identique avant et après'))
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    try:
        desk.audit('comptes56129_migration', {'compte': compte, 'copie': copie.name if copie else '', 'par': str(par)[:80], 'automatique': bool(automatique)})
    except Exception:   # noqa: BLE001 — l'audit ne défait pas une migration réussie
        pass
    return {'etat': 'migre', 'compte': compte, 'copie_de_securite': copie.name if copie else '',
            'message': ('Compte historique inscrit sous son identifiant actuel ; tables de messagerie inchangées (%d vérifiées). Copie de sécurité : %s.'
                        % (len(avant), copie.name)) if active else 'Messagerie non configurée : registre ouvert, aucun compte historique à inscrire.'}


def revenir(desk, par='cabinet'):
    """Retour arrière : le registre est vidé ; les tables de messagerie et ``config['mail']`` ne sont pas touchées."""
    db = desk.db
    if not _existe(db, 'comptes56129'):
        raise Stop('pas_de_migration')
    if db.execute('SELECT 1 FROM comptes56129 WHERE historique=0').fetchone():
        raise Stop('comptes_ajoutes')
    if db.in_transaction:
        db.commit()
    db.execute('BEGIN IMMEDIATE')
    try:
        avant = inventaire(db)
        compte = (db.execute('SELECT id FROM comptes56129 WHERE historique=1').fetchone() or [''])[0]
        db.execute('DELETE FROM identites56129 WHERE compte IN (SELECT id FROM comptes56129 WHERE historique=1)')
        db.execute('DELETE FROM comptes56129 WHERE historique=1')
        if inventaire(db) != avant:
            raise Stop('migration_incoherente')
        _ecrire_reglage(db, ETAT, 'retour')
        db.execute('INSERT INTO migration56129(le, par, action, compte, inventaire, resultat) VALUES(?,?,?,?,?,?)',
                   (_now(desk), str(par)[:80], 'retour', compte, json.dumps(avant, ensure_ascii=False), 'registre vidé ; tables de messagerie inchangées'))
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    try:
        desk.audit('comptes56129_retour', {'compte': compte, 'par': str(par)[:80]})
    except Exception:   # noqa: BLE001
        pass
    return {'etat': 'retour', 'message': 'Retour arrière fait : la messagerie fonctionne avec le seul compte historique, comme en 5.6.128.'}


def journal(desk, limite=20):
    if not _existe(desk.db, 'migration56129'):
        return []
    return [dict(zip(('le', 'par', 'action', 'compte', 'copie', 'resultat'), r)) for r in desk.db.execute(
        'SELECT le, par, action, compte, copie, resultat FROM migration56129 ORDER BY id DESC LIMIT ?', (int(limite),))]


# --------------------------------------------------------------------------------------------------------------------- lecture
def comptes(desk, migration_automatique=True):
    """Comptes inscrits, compte par défaut en tête. La première lecture inscrit le compte historique (jamais après un retour arrière)."""
    cle = str(desk.c.get('state_dir'))
    if migration_automatique and etat(desk) == 'absent' and cle not in _ECHECS_AUTOMATIQUES:
        try:
            migrer(desk, 'service', automatique=True)
        except Stop:
            _ECHECS_AUTOMATIQUES.add(cle)   # une seule tentative automatique par processus : l'administrateur relance d'un geste
    if not _existe(desk.db, 'comptes56129'):
        return []
    cles = ('id', 'libelle', 'adresse', 'fournisseur', 'historique', 'actif', 'ia', 'defaut', 'ordre', 'intervalle_minutes')
    return [dict(zip(cles, r)) for r in desk.db.execute(
        'SELECT %s FROM comptes56129 ORDER BY defaut DESC, ordre, libelle' % ','.join(cles))]


def identites(desk, compte):
    if not _existe(desk.db, 'identites56129'):
        return []
    cles = ('id', 'compte', 'adresse', 'nom', 'reponse_a', 'signature_texte', 'defaut', 'statut', 'origine')
    return [dict(zip(cles, r)) for r in desk.db.execute(
        'SELECT %s FROM identites56129 WHERE compte=? ORDER BY defaut DESC, adresse' % ','.join(cles), (str(compte),))]


def config_compte(desk, compte):
    """Configuration de messagerie d'un compte : celle du compte historique est ``config['mail']``, lue telle quelle."""
    if str(compte) == compte_historique(desk.c):
        return desk.c.get('mail') or {}
    if _existe(desk.db, 'comptes56129'):
        r = desk.db.execute('SELECT config FROM comptes56129 WHERE id=? AND historique=0', (str(compte),)).fetchone()
        if r and r[0]:
            return json.loads(r[0])
    raise Stop('compte_inconnu')


# --------------------------------------------------------------------------------------------------------------------- étape 2 : comptes
# Champs de connexion propres à un compte ajouté ; les règles du cabinet (exclusions, limites, durées) viennent de la messagerie historique.
CONNEXION = ('host', 'port', 'security', 'username', 'password_file', 'inbox', 'drafts', 'sent', 'trash', 'from_address', 'from_name',
             'signature', 'smtp')
SECURITES = ('ssl', 'starttls')
HOTE = __import__('re').compile(r'^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$')
ADRESSE = __import__('re').compile(r'^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,253}\.[A-Za-z]{2,}$')
MESSAGES.update({'compte_existant': 'Ce compte est déjà inscrit.', 'compte_inconnu': 'Compte inconnu.',
                 'hote_invalide': 'Serveur invalide : un nom d’hôte, sans « https:// » ni chemin.', 'port_invalide': 'Port invalide.',
                 'securite_invalide': 'Choisissez TLS direct ou STARTTLS (jamais de connexion en clair).',
                 'adresse_invalide': 'Adresse de courriel invalide.', 'mot_de_passe_requis': 'Mot de passe requis.',
                 'dossiers_confondus': 'Les dossiers Réception, Brouillons et Envoyés doivent être distincts.',
                 'compte_historique': 'Le compte historique se règle dans les réglages de la messagerie.'})


def _port(valeur, defaut):
    try:
        port = int(valeur or defaut)
    except (TypeError, ValueError):
        raise Stop('port_invalide') from None
    if not 1 <= port <= 65535:
        raise Stop('port_invalide')
    return port


def _securite(valeur, port, starttls_port):
    s = str(valeur or ('starttls' if port == starttls_port else 'ssl')).strip().lower()
    if s not in SECURITES:
        raise Stop('securite_invalide')
    return s


def _hote(valeur):
    h = str(valeur or '').strip().lower().rstrip('.')
    if not HOTE.match(h):
        raise Stop('hote_invalide')
    return h


def preparer_config(data):
    """Configuration d'un compte ajouté depuis le formulaire (sans le mot de passe, rangé à part au coffre). Contrôles de forme seulement."""
    d = data or {}
    adresse = str(d.get('adresse') or '').strip()
    if not ADRESSE.match(adresse):
        raise Stop('adresse_invalide')
    hote = _hote(d.get('hote_imap'))
    port = _port(d.get('port_imap'), 993)
    cfg = {'enabled': True, 'host': hote, 'port': port, 'security': _securite(d.get('securite_imap'), port, 143),
           'username': str(d.get('utilisateur') or adresse).strip()[:200], 'inbox': str(d.get('reception') or 'INBOX').strip()[:200],
           'drafts': str(d.get('brouillons') or 'Drafts').strip()[:200], 'sent': str(d.get('envoyes') or 'Sent').strip()[:200],
           'trash': str(d.get('corbeille') or 'Trash').strip()[:200], 'from_address': adresse,
           'from_name': str(d.get('nom') or '').strip()[:200], 'signature': str(d.get('signature') or '')[:4000]}
    if len({cfg['inbox'].casefold(), cfg['drafts'].casefold(), cfg['sent'].casefold()}) != 3:
        raise Stop('dossiers_confondus')
    if str(d.get('hote_smtp') or '').strip():
        ps = _port(d.get('port_smtp'), 587)
        cfg['smtp'] = {'host': _hote(d.get('hote_smtp')), 'port': ps, 'security': _securite(d.get('securite_smtp'), ps, 587),
                       'username': cfg['username']}
    return cfg


def config_pour(desk, compte):
    """Configuration complète pour relever ou écrire avec un compte : celle du cabinet, dont la messagerie est celle du compte.
    Compte historique : ``desk.c`` lui-même (rien ne change pour lui)."""
    if str(compte) == compte_historique(desk.c):
        return desk.c
    propre = config_compte(desk, compte)
    base = dict(desk.c.get('mail') or {})
    for k in CONNEXION:
        base.pop(k, None)
    base.pop('authentification', None)
    mail = dict(base, **propre)
    adresses = [mail.get('from_address')] + [a for a in (desk.c.get('mail') or {}).get('own_addresses') or []]
    mail['own_addresses'] = list(dict.fromkeys(a for a in adresses if a))   # les adresses du cabinet restent les siennes (jamais de réponse à soi-même)
    out = dict(desk.c, mail=mail, compte56129=str(compte))   # étape 5 : compte relu par le contrôle d'IA avant chaque appel (pause5629)
    out.pop('smtp', None)   # étape 3 : le serveur d'envoi du cabinet n'est jamais celui d'un compte ajouté (sans SMTP propre : pas d'envoi)
    return out


def ajouter(desk, par, data):
    """Inscrit un compte IMAP/SMTP ; le mot de passe va au coffre (jamais en base, jamais renvoyé). Aucun envoi, aucune connexion ici."""
    cfg = preparer_config(data)
    mot_de_passe = str((data or {}).get('mot_de_passe') or '')
    if not mot_de_passe:
        raise Stop('mot_de_passe_requis')
    from .messages5697 import compte_de
    ident = compte_de(cfg)
    comptes(desk)                    # le compte historique est inscrit d'abord (identifiant réservé)
    ensure_schema(desk)
    if ident == compte_historique(desk.c) or desk.db.execute('SELECT 1 FROM comptes56129 WHERE id=?', (ident,)).fetchone():
        raise Stop('compte_existant')
    from . import vault567
    from .common import digest
    coffre = Path(desk.c['state_dir']) / 'vault' / 'comptes56129'
    cfg['password_file'] = str(vault567.write(coffre / ('%s-%s.secret' % (digest(ident)[:16], uuid.uuid4().hex[:12])), mot_de_passe))
    if cfg.get('smtp'):
        cfg['smtp']['password_file'] = cfg['password_file']
    maintenant = _now(desk)
    ordre = (desk.db.execute('SELECT COALESCE(MAX(ordre), 0) + 1 FROM comptes56129').fetchone() or [1])[0]
    try:
        desk.db.execute('INSERT INTO comptes56129(id, libelle, adresse, fournisseur, config, historique, actif, ia, defaut, ordre, intervalle_minutes, '
                        'cree_le, modifie_le) VALUES(?,?,?,?,?,0,1,1,0,?,?,?,?)',
                        (ident, str((data or {}).get('libelle') or cfg['from_address']).strip()[:120], cfg['from_address'], 'imap',
                         json.dumps(cfg, ensure_ascii=False), ordre, 5, maintenant, maintenant))
        desk.db.execute('INSERT INTO identites56129(id, compte, adresse, nom, signature_texte, defaut, statut, origine, cree_le) VALUES(?,?,?,?,?,1,?,?,?)',
                        (uuid.uuid4().hex, ident, cfg['from_address'], cfg['from_name'], cfg['signature'], 'confirmee', 'adresse du compte', maintenant))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        Path(cfg['password_file']).unlink(missing_ok=True)
        raise
    desk.audit('comptes56129_ajout', {'compte': ident, 'par': str(par)[:80]})
    return {'compte': ident, 'message': 'Compte inscrit. Testez la connexion avant la première relève.'}


def _ajoute(desk, compte):
    r = desk.db.execute('SELECT historique FROM comptes56129 WHERE id=?', (str(compte),)).fetchone() if _existe(desk.db, 'comptes56129') else None
    if not r:
        raise Stop('compte_inconnu')
    if r[0]:
        raise Stop('compte_historique')


def tester(desk, compte, boite=None):
    """Connexion, identification et liste des dossiers, sans rien écrire sur le serveur. Les dossiers spéciaux (\\Sent, \\Drafts…) sont signalés."""
    cfg = config_pour(desk, compte)['mail']
    from . import mailbox as mbx
    box = boite or mbx.Mailbox(cfg)
    try:
        typ, donnees = box.conn.list()
        noms, speciaux = [], {}
        for ligne in donnees or []:
            texte = ligne.decode('utf-8', 'replace') if isinstance(ligne, bytes) else str(ligne)
            drapeaux = texte.split(')', 1)[0]
            nom = texte.rsplit(' ', 1)[-1].strip().strip('"')
            noms.append(nom)
            for special in ('\\Sent', '\\Drafts', '\\Trash', '\\Junk', '\\Archive'):
                if special.casefold() in drapeaux.casefold():
                    speciaux[special[1:].lower()] = nom
        manquants = [cfg[k] for k in ('inbox', 'drafts', 'sent') if cfg.get(k) and cfg[k] not in noms and cfg[k].upper() != 'INBOX']
    finally:
        if boite is None:
            box.close()
    _etat_releve(desk, compte, {'test': _now(desk), 'test_ok': not manquants})
    return {'ok': not manquants, 'dossiers': len(noms), 'speciaux': speciaux, 'manquants': manquants,
            'message': ('Connexion réussie : %d dossier(s).' % len(noms)) + (' Dossier(s) introuvable(s) : %s.' % ', '.join(manquants) if manquants else '')}


def suspendre(desk, par, compte, actif):
    _ajoute(desk, compte)
    if not isinstance(actif, bool):
        raise Stop('preference_invalide')
    desk.db.execute('UPDATE comptes56129 SET actif=?, modifie_le=? WHERE id=?', (int(actif), _now(desk), str(compte)))
    desk.db.commit()
    desk.audit('comptes56129_actif', {'compte': str(compte), 'actif': actif, 'par': str(par)[:80]})
    return {'message': 'Compte réactivé.' if actif else 'Compte suspendu : plus aucune relève ni envoi jusqu’à sa réactivation.'}


def retirer(desk, par, compte):
    """Retire un compte ajouté du registre et son mot de passe du coffre ; les courriels déjà relevés et leurs états restent."""
    _ajoute(desk, compte)
    cfg = config_compte(desk, compte)
    desk.db.execute('DELETE FROM identites56129 WHERE compte=?', (str(compte),))
    desk.db.execute('DELETE FROM comptes56129 WHERE id=? AND historique=0', (str(compte),))
    desk.db.execute("DELETE FROM settings WHERE key=?", ('comptes56129:releve:' + str(compte),))
    desk.db.commit()
    coffre = (Path(desk.c['state_dir']) / 'vault' / 'comptes56129').resolve()
    secret = Path(str(cfg.get('password_file') or ''))
    if secret.name and secret.resolve().parent == coffre:   # seul un fichier de ce coffre est supprimé, jamais un autre chemin
        secret.unlink(missing_ok=True)
    desk.audit('comptes56129_retrait', {'compte': str(compte), 'par': str(par)[:80]})
    return {'message': 'Compte retiré. Les courriels déjà relevés restent consultables.'}


def _etat_releve(desk, compte, valeurs):
    cle = 'comptes56129:releve:' + str(compte)
    etat_ = dict(_reglage(desk.db, cle) or {}, **valeurs)
    _ecrire_reglage(desk.db, cle, etat_)
    desk.db.commit()
    return etat_


def etat_releve(desk, compte):
    return _reglage(desk.db, 'comptes56129:releve:' + str(compte)) or {}


def relever_comptes_ajoutes(desk, moteur=None, activite=None):
    """Relève de chaque compte ajouté actif, l'un après l'autre : un compte en panne n'empêche jamais les autres (B1). Chaque passage
    utilise le moteur de relève habituel avec la configuration du compte : la clé de chaque message porte ce compte."""
    resultats = {}
    for c in comptes(desk):
        if c['historique'] or not c['actif']:
            continue
        if not c['ia']:   # étape 5 : IA désactivée pour ce compte — aucune analyse ; ses courriels restent lisibles dans la messagerie
            resultats[c['id']] = {'ia': False}
            _etat_releve(desk, c['id'], {'le': _now(desk), 'examines': 0, 'erreur': '', 'motif': 'ia_desactivee'})
            continue
        try:
            if moteur is None:
                from .engine import Engine
                e = Engine(config_pour(desk, c['id']))
            else:
                e = moteur(config_pour(desk, c['id']))
            if activite:
                e.activity = activite
            r = e.run()
            resultats[c['id']] = r
            _etat_releve(desk, c['id'], {'le': _now(desk), 'examines': int(r.get('examined') or 0), 'erreur': '',
                                          'motif': str(r.get('skipped') or ('occupe' if r.get('busy') else ''))})
        except Exception as ex:   # noqa: BLE001 — isolement des comptes : l'erreur est notée pour ce compte seul, sans son contenu
            code = str(ex).split(':')[0] if isinstance(ex, Stop) else type(ex).__name__
            resultats[c['id']] = {'erreur': code}
            _etat_releve(desk, c['id'], {'le': _now(desk), 'erreur': code[:80]})
    return resultats


# ------------------------------------------------------------------------------------- étape 3 : envoi depuis le compte qui a reçu
# Le brouillon d'un compte ajouté est dans SES Brouillons ; il part par SON serveur d'envoi, sous une de SES identités confirmées, et sa
# copie va dans SES Envoyés. Le module d'envoi ne change pas de logique : il reçoit le bureau « vu depuis le compte » (même base, mêmes
# réglages, même journal, configuration du compte). Le compte historique garde exactement le comportement de la 5.6.128.
MESSAGES.update({'compte_suspendu': 'Ce compte de messagerie est suspendu : rien ne part depuis lui jusqu’à sa réactivation.',
                 'identite_a_confirmer': 'Cette adresse d’envoi n’a pas encore été confirmée par l’administrateur : rien n’est parti.',
                 'identite_hors_compte': 'L’adresse d’expédition du brouillon n’est pas une identité de ce compte : rien n’est parti.',
                 'identite_d_un_autre_compte': 'L’adresse d’expédition appartient à un autre compte : envoyez depuis ce compte-là.',
                 'identite_a_choisir': 'Le message a été reçu sur plusieurs de vos adresses : choisissez celle de la réponse.',
                 'identite_inconnue': 'Adresse d’envoi inconnue pour ce compte.', 'identite_existante': 'Cette adresse est déjà une identité.'})


class VueCompte:
    """Le bureau vu depuis un compte ajouté : tout est celui du bureau (base, réglages, journal, audit), sauf la configuration ``c``."""

    def __init__(self, desk, compte, c):
        object.__setattr__(self, '_bureau', desk)
        object.__setattr__(self, 'compte56129', str(compte))
        object.__setattr__(self, 'c', c)

    def __getattr__(self, nom):
        return getattr(object.__getattribute__(self, '_bureau'), nom)

    def __setattr__(self, nom, valeur):
        setattr(object.__getattribute__(self, '_bureau'), nom, valeur)


def bureau(desk):
    return object.__getattribute__(desk, '_bureau') if isinstance(desk, VueCompte) else desk


def compte_de_vue(desk):
    """Compte ajouté d'une vue ; ``''`` pour le bureau lui-même (compte historique)."""
    return object.__getattribute__(desk, 'compte56129') if isinstance(desk, VueCompte) else ''


def vue(desk, compte, lecture=False):
    """Bureau vu depuis ``compte`` ; le compte historique (ou aucun) rend le bureau lui-même. Compte retiré : ``compte_inconnu`` ; compte
    suspendu : ``compte_suspendu``, sauf en ``lecture`` (rapprochement d'un envoi interrompu, qui ne fait que chercher dans Envoyés)."""
    desk = bureau(desk)
    compte = str(compte or '').strip()
    if not compte or not messagerie_active(desk.c) or compte == compte_historique(desk.c):
        return desk
    r = desk.db.execute('SELECT actif, historique FROM comptes56129 WHERE id=?', (compte,)).fetchone() if _existe(desk.db, 'comptes56129') else None
    if not r:
        raise Stop('compte_inconnu')
    if r[1]:
        return desk
    if not r[0] and not lecture:
        raise Stop('compte_suspendu')
    return VueCompte(desk, compte, config_pour(desk, compte))


def _adresse(valeur):
    from email.utils import parseaddr
    return parseaddr(str(valeur or ''))[1].strip()


def _proprietaires(desk, adresse):
    """(compte, statut, historique) de chaque identité inscrite à cette adresse (casse ignorée)."""
    if not adresse or not _existe(desk.db, 'identites56129'):
        return []
    return desk.db.execute('SELECT i.compte, i.statut, c.historique FROM identites56129 i JOIN comptes56129 c ON c.id=i.compte '
                           'WHERE lower(i.adresse)=lower(?)', (adresse,)).fetchall()


def expediteur(desk, msg):
    """Adresse d'enveloppe (MAIL FROM) du brouillon, cohérente avec son en-tête From (B2). Compte historique : l'adresse d'envoi configurée,
    comme en 5.6.128 ; seule une adresse appartenant à un compte AJOUTÉ est refusée. Compte ajouté : l'en-tête From doit être une identité
    CONFIRMÉE de ce compte (vide : son adresse) ; elle devient l'enveloppe."""
    de = _adresse(msg.get('From', ''))
    mail = desk.c.get('mail') or {}
    compte = compte_de_vue(desk)
    if not compte:
        if de and de.lower() != str(mail.get('from_address') or '').lower() and any(not h for _, _, h in _proprietaires(desk, de)):
            raise Stop('identite_d_un_autre_compte')
        return str(mail.get('from_address') or '')
    if not de:
        return str(mail.get('from_address') or '')
    lignes = _proprietaires(desk, de)
    propres = [r for r in lignes if r[0] == compte]
    if not propres:
        raise Stop('identite_d_un_autre_compte' if lignes else 'identite_hors_compte')
    if propres[0][1] != 'confirmee':
        raise Stop('identite_a_confirmer')
    return de


class IdentiteAChoisir(Stop):
    """Plusieurs identités du compte figurent parmi les adresses de réception : l'avocat choisit (``candidates``)."""

    def __init__(self, candidates):
        super().__init__('identite_a_choisir')
        self.candidates = list(candidates)


def identite_pour_reponse(desk, compte, recu, choix=''):
    """Identité d'une réponse au message ``recu`` arrivé sur ``compte`` : celle dont l'adresse figure parmi ses adresses de réception (To, Cc,
    Delivered-To, X-Original-To) ; plusieurs : ``IdentiteAChoisir`` ; aucune : l'identité par défaut du compte. ``choix`` : adresse retenue
    par l'avocat, qui doit être une identité confirmée du compte. Seules les identités confirmées sont proposées."""
    desk = bureau(desk)
    compte = str(compte or '').strip() or compte_historique(desk.c)
    liste = [i for i in identites(desk, compte) if i['statut'] == 'confirmee']
    if not liste and compte == compte_historique(desk.c):   # registre absent (avant migration) : l'adresse d'envoi configurée
        mail = desk.c.get('mail') or {}
        liste = [{'compte': compte, 'adresse': str(mail.get('from_address') or ''), 'nom': str(mail.get('from_name') or ''), 'reponse_a': '',
                  'defaut': 1, 'statut': 'confirmee'}]
    if choix:
        for i in liste:
            if i['adresse'].lower() == str(choix).strip().lower():
                return i
        raise Stop('identite_inconnue')
    from .mailbox import addresses
    recues = set()
    for entete in ('To', 'Cc', 'Delivered-To', 'X-Original-To'):
        for valeur in (recu.get_all(entete) or []):
            recues.update(a.lower() for a in addresses(str(valeur)))
    candidates = [i for i in liste if i['adresse'].lower() in recues]
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise IdentiteAChoisir(candidates)
    defaut = next((i for i in liste if i['defaut']), liste[0] if liste else None)
    if not defaut:
        raise Stop('identite_inconnue')
    return defaut


def ajouter_identite(desk, par, compte, adresse, nom='', reponse_a=''):
    """Alias d'un compte : inscrit À CONFIRMER (aucun envoi sous cette adresse avant la confirmation de l'administrateur)."""
    comptes(desk)
    if not _existe(desk.db, 'comptes56129') or not desk.db.execute('SELECT 1 FROM comptes56129 WHERE id=?', (str(compte),)).fetchone():
        raise Stop('compte_inconnu')
    adresse = str(adresse or '').strip()
    if not ADRESSE.match(adresse) or (reponse_a and not ADRESSE.match(str(reponse_a).strip())):
        raise Stop('adresse_invalide')
    lignes = _proprietaires(desk, adresse)
    if any(r[0] != str(compte) for r in lignes):
        raise Stop('identite_d_un_autre_compte')
    if lignes:
        raise Stop('identite_existante')
    desk.db.execute("INSERT INTO identites56129(id, compte, adresse, nom, reponse_a, signature_texte, signature_html, defaut, statut, origine, cree_le) "
                    "VALUES(?,?,?,?,?,'','',0,'a_confirmer','ajout',?)",
                    (uuid.uuid4().hex, str(compte), adresse, str(nom or '').strip()[:120], str(reponse_a or '').strip(), _now(desk)))
    desk.db.commit()
    desk.audit('comptes56129_identite', {'compte': str(compte), 'action': 'ajout', 'par': str(par)[:80]})
    return {'message': 'Adresse ajoutée, à confirmer avant tout envoi sous cette adresse.'}


def confirmer_identite(desk, par, compte, adresse):
    """L'administrateur confirme qu'une adresse peut servir d'expéditeur pour ce compte."""
    n = desk.db.execute("UPDATE identites56129 SET statut='confirmee' WHERE compte=? AND lower(adresse)=lower(?)",
                        (str(compte), str(adresse or '').strip())).rowcount if _existe(desk.db, 'identites56129') else 0
    if n != 1:
        raise Stop('identite_inconnue')
    desk.db.commit()
    desk.audit('comptes56129_identite', {'compte': str(compte), 'action': 'confirmation', 'par': str(par)[:80]})
    return {'message': 'Adresse confirmée : elle peut servir d’expéditeur pour ce compte.'}


# ---------------------------------------------------------------------------------------------------- étape 4 : interface
# Le compte affiché voyage dans l'ADRESSE de chaque appel de la messagerie (``?compte=…``, GET comme POST) : un seul endroit à lire, quel
# que soit le corps de la requête. ``*`` ou une liste ``a,b`` : boîte de réception unifiée (tous les comptes ou ceux choisis).
TOUS = '*'
# Routes qui travaillent depuis le compte désigné (vue du bureau) ; toute autre route qui recevrait un compte ajouté est refusée par le
# routeur central plutôt que de lire, à tort, le message de même numéro dans la boîte du cabinet.
PREFIXES_PAR_COMPTE = ('m5625/boite/', 'm5628/', 'm56106/boite/', 'm56127/sieve/', PREFIXE)   # étape 5 : règles et absence du serveur
NON_PRIS_EN_CHARGE = ()   # étape 5 : la réponse préparée par l'IA travaille aussi depuis un compte ajouté (si l'IA y est permise)
PAGES_UNIFIEES = 20                              # pages de la boîte unifiée (chaque compte est lu jusqu'à la page demandée)
MESSAGES.update({
    'compte_ajoute_non_pris_en_charge': 'Cette action n’est pas encore proposée pour un compte ajouté : elle reste réservée au compte du '
                                        'cabinet. Ouvrez le courriel dans son compte d’origine pour répondre ou le classer.',
    'selection_de_comptes_invalide': 'Choix de comptes invalide.',
    'compte_unique_requis': 'Dans la boîte de réception unifiée, les actions sur plusieurs courriels se font compte par compte : choisissez '
                            'un seul compte à gauche.',
    'identite_a_choisir': 'Plusieurs adresses de ce compte ont reçu ce message : choisissez celle qui répond avant d’envoyer.'})


def _ids(valeur):
    return [x.strip() for x in str(valeur or '').split(',') if x.strip()]


def selection(desk, valeur):
    """``None`` : un seul compte (ou aucun) désigné, liste ordinaire ; sinon la liste des comptes de la boîte unifiée (``*`` : tous les
    comptes actifs ; liste : ceux choisis, chacun devant être inscrit)."""
    valeur = str(valeur or '').strip()
    if not valeur:
        return None
    desk = bureau(desk)
    inscrits = [c for c in comptes(desk)]
    if valeur == TOUS:
        ids = [c['id'] for c in inscrits if c['actif'] or c['historique']]
        return ids if len(ids) > 1 else None
    ids = list(dict.fromkeys(_ids(valeur)))
    if len(ids) > 20 or any(len(x) > 200 for x in ids):
        raise Stop('selection_de_comptes_invalide')
    connus = {c['id'] for c in inscrits} | {compte_historique(desk.c)}
    if any(x not in connus for x in ids):
        raise Stop('compte_inconnu')
    return ids if len(ids) > 1 else None


def vue_demandee(desk, valeur, lecture=True):
    """Bureau vu depuis le compte désigné dans l'adresse ; rien, ``*`` ou plusieurs comptes : le bureau lui-même (la liste unifiée est
    servie à part). Lecture d'un compte suspendu permise (seuls la relève et l'envoi s'arrêtent)."""
    ids = _ids(valeur)
    if len(ids) != 1 or ids[0] == TOUS:
        return desk
    return vue(desk, ids[0], lecture=lecture)


def ajoute_designe(desk, valeur):
    """Vrai si l'adresse désigne au moins un compte ajouté (ni le compte historique, ni ``*``)."""
    desk = bureau(desk)
    hist = compte_historique(desk.c) if messagerie_active(desk.c) else ''
    return any(x not in (TOUS, hist) for x in _ids(valeur))


def garde_route(desk, name, args):
    """Routeur central (``web440.api``) : un compte ajouté désigné dans l'adresse n'atteint que les routes qui savent travailler depuis lui."""
    if not ajoute_designe(desk, (args or {}).get('compte')):
        return
    nom = str(name or '').split('?', 1)[0]
    if nom in NON_PRIS_EN_CHARGE or not nom.startswith(PREFIXES_PAR_COMPTE):
        raise Stop('compte_ajoute_non_pris_en_charge')


def boite_unifiee(desk, ids, page=1, query='', acteur=None, options=None, lister=None):
    """Boîte de réception de plusieurs comptes, du plus récent au plus ancien : chaque compte est lu par la liste habituelle (droits,
    filtres, épingles), depuis sa propre vue ; chaque ligne porte son compte (badge), son dossier et son UIDVALIDITY, que les actions
    renvoient. Un compte en panne ne prive jamais des autres : il est signalé (``pannes``)."""
    from . import boite5625
    lister = lister or boite5625.listing
    desk = bureau(desk)
    libelles = {c['id']: c['libelle'] for c in comptes(desk)}
    try:
        page = min(PAGES_UNIFIEES, max(1, int(page or 1)))
    except (TypeError, ValueError):
        page = 1
    items, total, pannes, couverture = [], 0, [], None
    for cid in ids:
        try:
            v = vue(desk, cid, lecture=True)
            p = 1
            while True:
                r = lister(v, p, query, acteur=acteur, options=options)
                for x in r['items']:
                    x.update(compte=cid, compte_libelle=libelles.get(cid, cid), folder=r['folder'], uidvalidity=str(r.get('uidvalidity') or ''))
                items.extend(r['items'])
                if p == 1:
                    total += int(r.get('total') or 0)
                    if r.get('couverture'):
                        couverture = dict(r['couverture'])
                if p >= page or p >= int(r.get('pages') or 1):
                    break
                p += 1
        except Stop as ex:
            code = str(ex).split(':')[0]
            from .erreurs5634 import explain
            pannes.append({'compte': cid, 'libelle': libelles.get(cid, cid), 'erreur': code, 'message': MESSAGES.get(code) or explain(code)})
        except Exception as ex:   # noqa: BLE001 — serveur injoignable : ce compte seul est signalé, sans détail technique
            pannes.append({'compte': cid, 'libelle': libelles.get(cid, cid), 'erreur': type(ex).__name__,
                           'message': 'Serveur de messagerie injoignable pour ce compte.'})
    tri = (options or {}).get('tri') or 'date_desc'
    import re
    from email.utils import parseaddr
    champ = tri.split('_')[0]
    if champ == 'expediteur':
        cle = lambda x: ((parseaddr(x['from'])[0] or parseaddr(x['from'])[1]).casefold(), x['date'])   # noqa: E731
    elif champ == 'objet':
        cle = lambda x: (re.sub(r'^(?:(?:re|tr|fwd?)\s*:\s*)+', '', x['subject'], flags=re.I).casefold(), x['date'])   # noqa: E731
    else:
        cle = lambda x: x['date']   # noqa: E731
    items.sort(key=cle, reverse=tri.endswith('_desc'))
    items.sort(key=lambda x: not x.get('epingle'))   # tri stable : les épinglés restent en tête
    taille = (options or {}).get('taille') or boite5625.PAGE
    out = {'unifiee': True, 'comptes': list(ids), 'folder': '', 'page': page, 'pages': min(PAGES_UNIFIEES, max(1, (total + taille - 1) // taille)),
           'total': total, 'items': items[(page - 1) * taille:page * taille], 'query': str(query or ''), 'tri': tri, 'taille': taille, 'pannes': pannes}
    if couverture:
        out['couverture'] = couverture
    return out


def liste_pour_ecran(desk, utilisateur, role):
    """Comptes proposés au sélecteur de la messagerie (aucun secret, aucune configuration), préférences de rédaction de la personne."""
    desk = bureau(desk)
    lignes = comptes(desk) if messagerie_active(desk.c) else []
    out = [{'id': c['id'], 'libelle': c['libelle'], 'adresse': c['adresse'], 'historique': bool(c['historique']), 'actif': bool(c['actif']),
            'defaut': bool(c['defaut'])} for c in lignes]
    try:
        from .pgp56129 import disponible
        pgp = disponible()
    except Exception:   # noqa: BLE001
        pgp = False
    return {'comptes': out, 'preferences': preferences(desk, utilisateur), 'administrateur': role == 'administrateur', 'pgp': pgp}


def _identites_confirmees(desk, compte):
    liste = [i for i in identites(desk, compte) if i['statut'] == 'confirmee']
    if not liste and compte == compte_historique(desk.c):
        mail = desk.c.get('mail') or {}
        liste = [{'compte': compte, 'adresse': str(mail.get('from_address') or ''), 'nom': str(mail.get('from_name') or ''), 'reponse_a': '',
                  'defaut': 1, 'statut': 'confirmee'}]
    return [i for i in liste if i['adresse']]


def identite_de_redaction(desk, recu=None, choix=''):
    """Identité proposée à l'ouverture d'une rédaction depuis la vue ``desk`` : pour une réponse, celle qui a reçu le message (plusieurs :
    choix demandé, aucune présélectionnée) ; sinon l'identité par défaut du compte. Rend aussi la liste des identités confirmées."""
    compte = compte_de_vue(desk) or compte_historique(bureau(desk).c)
    base = bureau(desk)
    try:
        liste = _identites_confirmees(base, compte)
    except Exception:   # noqa: BLE001 — registre illisible : la rédaction garde l'adresse configurée
        liste = []
    libelle = next((c['libelle'] for c in comptes(base, migration_automatique=False) if c['id'] == compte), '') if _existe(base.db, 'comptes56129') else ''
    out = {'compte': compte_de_vue(desk), 'compte_libelle': libelle,
           'identites': [{'adresse': i['adresse'], 'nom': i['nom']} for i in liste], 'identite': '', 'identite_a_choisir': False}
    if not liste:
        return out
    try:
        if choix:
            i = identite_pour_reponse(desk, compte, recu if recu is not None else _vide(), choix)
        elif recu is not None:
            i = identite_pour_reponse(desk, compte, recu)
        else:
            i = next((x for x in liste if x['defaut']), liste[0])
        out['identite'] = i['adresse']
    except IdentiteAChoisir as ex:
        out.update(identite_a_choisir=True, candidates=[x['adresse'] for x in ex.candidates])
    except Stop:
        pass
    return out


def _vide():
    from email.message import EmailMessage
    return EmailMessage()


def identite_du_message(desk, recu=None, choix='', envoyer=False):
    """Identité qui signe un brouillon (en-tête From) : celle choisie (confirmée, sinon refus) ; pour une réponse sans choix, celle qui a
    reçu le message ; plusieurs possibles et envoi demandé : refus ``identite_a_choisir`` ; ``None`` : l'adresse configurée du compte."""
    compte = compte_de_vue(desk) or compte_historique(bureau(desk).c)
    choix = str(choix or '').strip()
    if choix:
        return identite_pour_reponse(desk, compte, recu if recu is not None else _vide(), choix)
    if recu is None:
        return None
    try:
        return identite_pour_reponse(desk, compte, recu)
    except IdentiteAChoisir:
        if envoyer:
            raise Stop('identite_a_choisir') from None
        return None
    except Stop:
        return None


def adresses_du_compte(desk):
    """Adresses du compte de la vue (identités confirmées ou non) : exclues des destinataires de « Répondre à tous »."""
    compte = compte_de_vue(desk) or compte_historique(bureau(desk).c)
    try:
        return {i['adresse'].lower() for i in identites(bureau(desk), compte)}
    except Exception:   # noqa: BLE001
        return set()


# ---------------------------------------------------------------------------------------------------- étape 5 : IA par compte
MESSAGES.update({'ia_desactivee_pour_ce_compte': 'L’IA est désactivée pour ce compte de messagerie : aucune analyse ni réponse préparée.'})


def ia_autorisee(desk, compte):
    """Refus ``ia_desactivee_pour_ce_compte`` si l'administrateur a retiré l'IA de ce compte ajouté (le compte historique suit les réglages
    d'IA du cabinet)."""
    desk = bureau(desk)
    compte = str(compte or '').strip()
    if not compte or not messagerie_active(desk.c) or compte == compte_historique(desk.c) or not _existe(desk.db, 'comptes56129'):
        return
    r = desk.db.execute('SELECT ia, historique FROM comptes56129 WHERE id=?', (compte,)).fetchone()
    if not r:
        raise Stop('compte_inconnu')
    if not r[1] and not r[0]:
        raise Stop('ia_desactivee_pour_ce_compte')


def regler_ia(desk, par, compte, ia):
    """Administrateur : IA permise ou non pour un compte ajouté (analyse à la relève, réponse préparée)."""
    if not isinstance(ia, bool):
        raise Stop('preference_invalide')
    _ajoute(desk, compte)
    desk.db.execute('UPDATE comptes56129 SET ia=?, modifie_le=? WHERE id=?', (1 if ia else 0, _now(desk), str(compte)))
    desk.db.commit()
    desk.audit('comptes56129_ia', {'compte': str(compte), 'ia': ia, 'par': str(par)[:80]})
    return {'message': 'IA permise pour ce compte.' if ia else 'IA désactivée pour ce compte : aucune analyse ni réponse préparée.'}


# --------------------------------------------------------------------------------------------------------------------- préférences
def preferences(desk, utilisateur):
    p = _reglage(desk.db, PREFERENCES + str(utilisateur or 'cabinet')[:80]) or {}
    return {k: p.get(k) is True for k in PREFERENCES_DEFAUT}


def regler_preferences(desk, utilisateur, data):
    nouvelles = preferences(desk, utilisateur)
    for k in PREFERENCES_DEFAUT:
        if k in (data or {}):
            if not isinstance(data[k], bool):
                raise Stop('preference_invalide')
            nouvelles[k] = data[k]
    _ecrire_reglage(desk.db, PREFERENCES + str(utilisateur or 'cabinet')[:80], nouvelles)
    desk.db.commit()
    return nouvelles


def mode_redaction(prefs, sorte):
    """« plein_ecran » ou « volet » : nouveau message selon ``new_fullscreen`` ; répondre, répondre à tous et transférer selon ``reply_fullscreen``."""
    cle = 'new_fullscreen' if sorte == 'new' else 'reply_fullscreen'
    return 'plein_ecran' if (prefs or {}).get(cle) is True else 'volet'


# --------------------------------------------------------------------------------------------------------------------- page
def section_html(desk, prefix, owner, role):
    from html import escape as e
    lignes = comptes(desk)
    admin = role == 'administrateur'
    def releve(c):
        if c['historique']:
            return 'relève habituelle'
        if not c['actif']:
            return 'suspendu'
        if not c['ia']:
            return 'sans IA (consultation seulement)'
        r = etat_releve(desk, c['id'])
        if r.get('erreur'):
            return 'en panne (%s)' % e(MESSAGES.get(r['erreur']) or r['erreur'])
        return ('relevé le %s' % e(str(r['le'])[:16].replace('T', ' '))) if r.get('le') else 'jamais relevé'

    def gestes_compte(c):
        if not admin or c['historique']:
            return ''
        cible = '<input type="hidden" name="compte" value="%s">' % e(c['id'], quote=True)
        return ('<form class="m5-form m5-inline" data-api="%stester">%s<button class="ax-btn ghost" type="submit">Tester</button><p role="status" '
                'class="m5-status"></p></form><form class="m5-form m5-inline" data-api="%ssuspendre" data-reload="1">%s<input type="hidden" '
                'name="actif" value="%s"><button class="ax-btn ghost" type="submit">%s</button></form><form class="m5-form m5-inline" '
                'data-api="%sretirer" data-reload="1" data-confirm="Retirer ce compte ? Les courriels déjà relevés restent.">%s<button '
                'class="ax-btn ghost" type="submit">Retirer</button></form><form class="m5-form m5-inline" data-api="%sia" data-reload="1">%s'
                '<input type="hidden" name="ia" value="%s"><button class="ax-btn ghost" type="submit">%s</button></form>') % (
            PREFIXE, cible, PREFIXE, cible, 'false' if c['actif'] else 'true', 'Suspendre' if c['actif'] else 'Réactiver', PREFIXE, cible,
            PREFIXE, cible, 'false' if c['ia'] else 'true', 'Désactiver l’IA' if c['ia'] else 'Permettre l’IA')
    def identites_html(c):   # étape 4 : alias du compte — ajouter et confirmer depuis l'écran (administrateur)
        cible = '<input type="hidden" name="compte" value="%s">' % e(c['id'], quote=True)
        items = []
        for i in identites(desk, c['id']):
            geste = ''
            if admin and i['statut'] == 'a_confirmer':
                geste = ('<form class="m5-form m5-inline" data-api="%sidentite/confirmer" data-reload="1" data-confirm="Confirmer que %s peut '
                         'servir d’expéditeur pour ce compte ?">%s<input type="hidden" name="adresse" value="%s"><button class="ax-btn ghost" '
                         'type="submit">Confirmer</button><p role="status" class="m5-status"></p></form>') % (
                    PREFIXE, e(i['adresse'], quote=True), cible, e(i['adresse'], quote=True))
            items.append('<li>%s%s%s%s</li>' % (e(i['adresse']), (' — ' + e(i['nom'])) if i['nom'] else '',
                                                 ' <span class="ax-badge">à confirmer</span>' if i['statut'] == 'a_confirmer' else
                                                 (' <span class="ax-badge">par défaut</span>' if i['defaut'] else ''), geste))
        liste = '<ul class="cp129-identites">%s</ul>' % ''.join(items) if items else '—'
        if not admin:
            return liste
        return liste + ('<details class="cp129-alias"><summary>Ajouter une adresse</summary><form class="m5-form" data-api="%sidentite/ajouter" '
                        'data-reload="1" autocomplete="off">%s<label>Adresse <input name="adresse" type="email" required></label><label>Nom '
                        'affiché <input name="nom"></label><label>Répondre à (facultatif) <input name="reponse_a" type="email"></label><p '
                        'class="ax-muted">L’adresse reste « à confirmer » : rien ne part sous elle avant votre confirmation.</p><button '
                        'class="ax-btn" type="submit">Ajouter</button><p role="status" class="m5-status"></p></form></details>') % (PREFIXE, cible)

    rows = ''.join('<tr><th scope="row">%s%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(c['libelle']), ' <span class="ax-badge">par défaut</span>' if c['defaut'] else '', e(c['id']),
        'historique (réglages de la messagerie)' if c['historique'] else e(c['fournisseur']),
        identites_html(c),
        releve(c), gestes_compte(c))
        for c in lignes)
    etat_txt = {'migre': 'compte historique inscrit', 'retour': 'retour arrière fait (messagerie à compte unique)', 'absent': 'non migré'}[etat(desk)]
    gestes = ''
    if admin:
        gestes = ('<div class="cp129-gestes"><form class="m5-form m5-inline" data-api="%sessai"><button class="ax-btn ghost" type="submit">Essai à blanc'
                  '</button><p role="status" class="m5-status"></p></form><form class="m5-form m5-inline" data-api="%smigrer" data-reload="1"><button '
                  'class="ax-btn ghost" type="submit">Migrer</button><p role="status" class="m5-status"></p></form><form class="m5-form m5-inline" '
                  'data-api="%srevenir" data-reload="1" data-confirm="Revenir à la messagerie à compte unique ? Les réglages et les messages ne '
                  'changent pas."><button class="ax-btn ghost" type="submit">Revenir en arrière</button><p role="status" class="m5-status"></p>'
                  '</form></div>') % (PREFIXE, PREFIXE, PREFIXE)
        gestes += ('<details class="cp129-ajout"><summary>Ajouter un compte</summary><form class="m5-form" data-api="%sajouter" data-reload="1" '
                   'autocomplete="off"><label>Libellé <input name="libelle" placeholder="Administration"></label><label>Adresse <input name="adresse" '
                   'type="email" required></label><label>Nom affiché <input name="nom"></label><fieldset><legend>Réception (IMAP)</legend><label>Serveur '
                   '<input name="hote_imap" required></label><label>Port <input name="port_imap" inputmode="numeric" value="993"></label><label>Sécurité '
                   '<select name="securite_imap"><option value="ssl">TLS direct</option><option value="starttls">STARTTLS</option></select></label>'
                   '<label>Utilisateur <input name="utilisateur" placeholder="l’adresse, le plus souvent"></label><label>Mot de passe <input '
                   'name="mot_de_passe" type="password" required autocomplete="new-password"></label><label>Réception <input name="reception" '
                   'value="INBOX"></label><label>Brouillons <input name="brouillons" value="Drafts"></label><label>Envoyés <input name="envoyes" '
                   'value="Sent"></label></fieldset><fieldset><legend>Envoi (SMTP, facultatif)</legend><label>Serveur <input name="hote_smtp">'
                   '</label><label>Port <input name="port_smtp" inputmode="numeric" value="587"></label><label>Sécurité <select name="securite_smtp">'
                   '<option value="starttls">STARTTLS</option><option value="ssl">TLS direct</option></select></label></fieldset><p class="ax-muted">'
                   'Le mot de passe est rangé dans le coffre de ce poste ; il n’est jamais affiché ni exporté en clair.</p><button class="ax-btn" '
                   'type="submit">Inscrire le compte</button><p role="status" class="m5-status"></p></form></details>') % PREFIXE
    j = ''.join('<li>%s — %s%s</li>' % (e(str(x['le'])[:16].replace('T', ' ')), e(x['action'].replace('_', ' ')),
                                         ' (copie %s)' % e(x['copie']) if x['copie'] else '') for x in journal(desk, 5))
    p = preferences(desk, owner)
    prefs = ('<form class="m5-form" data-api="%spreferences"><fieldset><legend>Rédaction des messages</legend><label><input type="checkbox" '
             'name="new_fullscreen"%s> Ouvrir les nouveaux messages en plein écran</label><label><input type="checkbox" name="reply_fullscreen"%s> '
             'Ouvrir les réponses aux messages en plein écran (répondre, répondre à tous, transférer)</label></fieldset><button class="ax-btn ghost" '
             'type="submit">Enregistrer</button><p role="status" class="m5-status"></p></form>') % (
        PREFIXE, ' checked' if p['new_fullscreen'] else '', ' checked' if p['reply_fullscreen'] else '')
    return ('<section class="ax-card cp129" id="comptes56129"><h2>Comptes de messagerie</h2><p class="ax-muted">Le compte du cabinet garde '
            'exactement son identifiant : messages, états et règles restent rattachés. État : %s.</p><table class="vf-table"><thead><tr><th>Compte'
            '</th><th>Identifiant</th><th>Type</th><th>Identités</th><th>Relève</th><th></th></tr></thead><tbody>%s</tbody></table>%s%s%s</section>') % (
        e(etat_txt), rows or '<tr><td colspan="6">Aucun compte inscrit.</td></tr>', gestes,
        '<details><summary>Journal de la migration</summary><ul>%s</ul></details>' % j if j else '', prefs)


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):   # étape 4 : comptes du sélecteur de la messagerie (ceux qui lisent la messagerie)
        return reste == 'liste' and role in ('administrateur', 'avocat')
    if method != 'POST':
        return False
    if reste == 'preferences':
        return role in ('administrateur', 'avocat', 'assistant')
    return reste in ('essai', 'migrer', 'revenir', 'ajouter', 'tester', 'suspendre', 'retirer', 'identite/ajouter',
                     'identite/confirmer', 'ia') and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            out = liste_pour_ecran(desk, owner, role)
            return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
                    'headers': [('Cache-Control', 'private, no-store')]}
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'essai':
            p = plan(desk)
            out = dict(p, message=('Essai à blanc : %s ; %d identité(s) ; %d table(s) de messagerie inventoriée(s) ; rien n’a été écrit.' % (
                'compte %s inscrit sous son identifiant actuel' % p['compte']['id'] if p['compte'] else 'aucun compte historique (messagerie non configurée)',
                len(p['identites']), len(p['inventaire']))))
        elif reste == 'migrer':
            out = migrer(desk, owner)
        elif reste == 'revenir':
            out = revenir(desk, owner)
        elif reste == 'ajouter':
            out = ajouter(desk, owner, d)
        elif reste == 'tester':
            _ajoute(desk, d.get('compte'))
            out = tester(desk, d.get('compte'))
        elif reste == 'suspendre':
            out = suspendre(desk, owner, d.get('compte'), {'true': True, 'false': False}.get(str(d.get('actif')).lower(), d.get('actif')))
        elif reste == 'retirer':
            out = retirer(desk, owner, d.get('compte'))
        elif reste == 'identite/ajouter':
            out = ajouter_identite(desk, owner, d.get('compte'), d.get('adresse'), d.get('nom') or '', d.get('reponse_a') or '')
        elif reste == 'ia':
            out = regler_ia(desk, owner, d.get('compte'), {'true': True, 'false': False}.get(str(d.get('ia')).lower(), d.get('ia')))
        elif reste == 'identite/confirmer':
            out = confirmer_identite(desk, owner, d.get('compte'), d.get('adresse'))
        else:
            prefs = regler_preferences(desk, owner, d)
            out = {'preferences': prefs, 'message': 'Réglages de rédaction enregistrés.'}
        return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}
    except Stop as ex:
        code = str(ex).split(':')[0]
        from .erreurs5634 import explain
        statut = ('403 Forbidden' if code == 'role_insuffisant' else '404 Not Found' if code in ('compte_inconnu', 'identite_inconnue') else
                  '409 Conflict' if code in ('comptes_ajoutes', 'migration_incoherente', 'compte_existant', 'identite_existante',
                                             'identite_d_un_autre_compte') else '422 Unprocessable Entity')
        return {'status': statut, 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': MESSAGES.get(code) or explain(code)}, ensure_ascii=False),
                'headers': [('Cache-Control', 'private, no-store')]}

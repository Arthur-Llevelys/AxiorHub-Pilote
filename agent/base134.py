"""5.6.134 (lot AZ) : base de la conduite des dossiers — PostgreSQL ou base intégrée, avec le même code.

Décision de l'avocat (2026-12-25) : PostgreSQL par défaut pour une installation NEUVE ; une installation existante garde la base intégrée et ne
change que sur accord. PostgreSQL reçoit les tables de la conduite (plans, versions, signaux, travaux, projets préparés) et les discussions avec
l'IA (``fils134``) ; dossiers, courriels, documents, agenda et facturation restent dans la base intégrée d'AxiorHub.

- **Aucun repli silencieux** : si PostgreSQL est choisi mais absent, la conduite attend, l'écran le dit et propose « Réessayer » ou « Continuer
  sur la base intégrée ». Les événements restent dans le relais (``passerelle134``) : rien n'est perdu.
- **Identité du cabinet** dans la clé de chaque table : deux cabinets sur un même serveur ne se voient jamais.
- **Liaison** : hors de la machine, TLS avec certificat contrôlé (``verify-full``), sans exception. Le réseau interne des conteneurs n'est admis
  que s'il est décrit par l'installation, jamais par l'écran.
- **Une connexion par usage**, courte : aucune connexion morte à réparer ; le motif d'origine d'une panne reste attaché à l'erreur.
- Mot de passe rangé dans le coffre (``vault567``), jamais dans les réglages ni au journal."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import time

from .common import Stop

CHOIX = 'base134:choix'
MIGRATION = 'base134:migration'          # posé pendant un changement de base ; périmé après une heure (ordinateur éteint)
FICHIER = 'conduite134.sqlite3'
SECRET = ('secrets134', 'base.secret')
VERSION = 1
LOCALES = ('127.0.0.1', '::1', 'localhost')
MOTEURS = {'sqlite': 'Base intégrée', 'postgresql': 'PostgreSQL'}
TABLES = {                         # table : (colonnes dans l'ordre, clé) — sert aussi à la copie et à la comparaison
    'az134_plan': (('cabinet', 'dossier', 'revision', 'profil', 'mode', 'etat', 'contenu', 'cree', 'modifie'), ('cabinet', 'dossier')),
    'az134_trace': (('cabinet', 'dossier', 'revision', 'operation', 'empreinte', 'acteur', 'action', 'motif', 'contenu', 'le'), ('cabinet', 'dossier', 'revision')),
    'az134_signal': (('cabinet', 'id', 'dossier', 'genre', 'etapes', 'objet', 'version', 'titre', 'gravite', 'etat', 'survenu', 'recu', 'vu_par', 'vu_le'), ('cabinet', 'id')),
    'az134_job': (('cabinet', 'id', 'dossier', 'etape', 'producteur', 'ia', 'empreinte', 'args', 'etat', 'essais', 'maximum', 'jeton', 'bail', 'suivant', 'motif',
                   'detail', 'resultat', 'cree', 'modifie'), ('cabinet', 'id')),
    'az134_essai': (('cabinet', 'job', 'numero', 'debut', 'fin', 'issue', 'motif', 'detail'), ('cabinet', 'job', 'numero')),
    'az134_projet': (('cabinet', 'id', 'dossier', 'etape', 'version', 'titre', 'texte', 'genere', 'empreinte', 'donnees', 'auteur', 'cree'), ('cabinet', 'id')),
}
ENTIERS = {'revision', 'ia', 'essais', 'maximum', 'bail', 'suivant', 'numero', 'version'}
SCHEMA = (
    'CREATE TABLE IF NOT EXISTS az134_schema(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL)',
    "CREATE TABLE IF NOT EXISTS az134_plan(cabinet TEXT NOT NULL, dossier TEXT NOT NULL, revision BIGINT NOT NULL, profil TEXT NOT NULL, mode TEXT NOT NULL, "
    "etat TEXT NOT NULL, contenu TEXT NOT NULL, cree TEXT NOT NULL, modifie TEXT NOT NULL, PRIMARY KEY(cabinet,dossier))",
    "CREATE TABLE IF NOT EXISTS az134_trace(cabinet TEXT NOT NULL, dossier TEXT NOT NULL, revision BIGINT NOT NULL, operation TEXT NOT NULL, empreinte TEXT NOT NULL, "
    "acteur TEXT NOT NULL, action TEXT NOT NULL, motif TEXT NOT NULL, contenu TEXT NOT NULL, le TEXT NOT NULL, PRIMARY KEY(cabinet,dossier,revision), "
    "UNIQUE(cabinet,dossier,operation))",
    "CREATE TABLE IF NOT EXISTS az134_signal(cabinet TEXT NOT NULL, id TEXT NOT NULL, dossier TEXT NOT NULL, genre TEXT NOT NULL, etapes TEXT NOT NULL, "
    "objet TEXT NOT NULL, version BIGINT NOT NULL, titre TEXT NOT NULL, gravite TEXT NOT NULL, etat TEXT NOT NULL, survenu TEXT NOT NULL, recu TEXT NOT NULL, "
    "vu_par TEXT NOT NULL, vu_le TEXT NOT NULL, PRIMARY KEY(cabinet,id))",
    'CREATE INDEX IF NOT EXISTS az134_signal_dossier ON az134_signal(cabinet,dossier,etat)',
    "CREATE TABLE IF NOT EXISTS az134_job(cabinet TEXT NOT NULL, id TEXT NOT NULL, dossier TEXT NOT NULL, etape TEXT NOT NULL, producteur TEXT NOT NULL, "
    "ia BIGINT NOT NULL, empreinte TEXT NOT NULL, args TEXT NOT NULL, etat TEXT NOT NULL, essais BIGINT NOT NULL, maximum BIGINT NOT NULL, jeton TEXT NOT NULL, "
    "bail BIGINT NOT NULL, suivant BIGINT NOT NULL, motif TEXT NOT NULL, detail TEXT NOT NULL, resultat TEXT NOT NULL, cree TEXT NOT NULL, modifie TEXT NOT NULL, "
    "PRIMARY KEY(cabinet,id))",
    'CREATE INDEX IF NOT EXISTS az134_job_file ON az134_job(cabinet,etat,suivant)',
    "CREATE UNIQUE INDEX IF NOT EXISTS az134_job_actif ON az134_job(cabinet,dossier,etape) WHERE etat IN ('attente','en_cours')",
    "CREATE TABLE IF NOT EXISTS az134_essai(cabinet TEXT NOT NULL, job TEXT NOT NULL, numero BIGINT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL, "
    "issue TEXT NOT NULL, motif TEXT NOT NULL, detail TEXT NOT NULL, PRIMARY KEY(cabinet,job,numero))",
    "CREATE TABLE IF NOT EXISTS az134_projet(cabinet TEXT NOT NULL, id TEXT NOT NULL, dossier TEXT NOT NULL, etape TEXT NOT NULL, version BIGINT NOT NULL, "
    "titre TEXT NOT NULL, texte TEXT NOT NULL, genere TEXT NOT NULL, empreinte TEXT NOT NULL, donnees TEXT NOT NULL, auteur TEXT NOT NULL, cree TEXT NOT NULL, "
    "PRIMARY KEY(cabinet,id), UNIQUE(cabinet,dossier,etape,version))",
)
MESSAGES = {
    'base134_a_regler': 'PostgreSQL est prévu pour la conduite des dossiers, mais il n’est pas encore réglé. Réglez-le, ou continuez sur la base intégrée.',
    'base134_indisponible': 'PostgreSQL ne répond pas. La conduite des dossiers attend ; le reste d’AxiorHub fonctionne.',
    'base134_occupee': 'La base de la conduite est occupée. Réessayez dans un instant.',
    'base134_pilote_absent': 'Le composant qui relie AxiorHub à PostgreSQL n’est pas installé ici. Réinstallez AxiorHub, ou continuez sur la base intégrée.',
    'base134_acces_refuse': 'PostgreSQL a refusé la connexion : vérifiez l’utilisateur, le mot de passe et le nom de la base.',
    'base134_certificat': 'La liaison chiffrée avec PostgreSQL n’a pas pu être vérifiée. Demandez à votre informaticien le certificat du serveur.',
    'base134_droits': 'L’utilisateur PostgreSQL n’a pas le droit de créer les tables de la conduite.',
    'base134_creer_droits': 'Ce compte PostgreSQL n’a pas le droit de créer une base. Utilisez le compte d’administration du serveur (souvent « postgres »).',
    'base134_nom_pris': 'Une base ou un utilisateur du même nom existe déjà sur ce serveur et n’appartient pas à ce cabinet. Rien n’a été modifié.',
    'base134_encodage': 'La base PostgreSQL doit être en UTF-8.',
    'base134_reglage': 'Vérifiez l’adresse, le port, le nom de la base et l’utilisateur.',
    'base134_migration': 'La conduite des dossiers change de base. Elle reprend dans quelques instants.',
    'base134_travail_en_cours': 'Une préparation est en cours. Attendez sa fin, ou arrêtez-la, puis recommencez.',
    'base134_cible_pleine': 'Cette base contient déjà une conduite pour ce cabinet. Confirmez son remplacement : une copie en sera gardée.',
    'base134_copie_differente': 'La copie ne correspond pas à l’original. Rien n’a changé : vos données restent où elles étaient.',
    'base134_copie_absente': 'Aucune copie de sauvegarde de la conduite n’a été trouvée.',
    'base134_deja': 'PostgreSQL est déjà utilisé. Revenez d’abord à la base intégrée pour changer de serveur.',
    'base134_plus_recente': 'Cette base a été écrite par une version plus récente d’AxiorHub. Mettez AxiorHub à jour.',
}


def _propre(v):
    """Un texte accepté partout : ni caractère nul, ni moitié de caractère (refusés par PostgreSQL)."""
    if isinstance(v, bool):
        return int(v)
    return v.replace('\0', '').encode('utf-8', 'replace').decode('utf-8') if isinstance(v, str) else v


class Base:
    """Une connexion ouverte. ``x`` écrit, ``un`` et ``tous`` lisent ; mêmes requêtes (``?``) des deux côtés."""

    def __init__(self, cn, pg, cabinet):
        self.cn, self.pg, self.cabinet, self._dedans = cn, pg, cabinet, False

    def x(self, sql, *p):
        return self.cn.execute(sql.replace('%', '%%').replace('?', '%s') if self.pg else sql, tuple(_propre(v) for v in p))

    def un(self, sql, *p):
        r = self.x(sql, *p).fetchone()
        return dict(r) if r is not None else None

    def tous(self, sql, *p):
        return [dict(r) for r in self.x(sql, *p).fetchall()]

    @contextmanager
    def transaction(self, libre=False):
        """Tout ou rien ; une transaction dans une transaction est une erreur de programme.

        Une connexion ouverte avant un changement de base ne doit rien écrire dans l'ancienne : ce serait perdu sans un mot. Chaque écriture
        attend donc la fin du changement, puis est refusée si cette base a été quittée. ``libre`` : création des tables et changement lui-même."""
        if self._dedans:
            raise RuntimeError('transaction134_imbriquee')
        self._dedans = True
        self.cn.execute('BEGIN' if self.pg else 'BEGIN IMMEDIATE')
        try:
            if not libre:
                if self.pg:
                    self.x('SELECT pg_advisory_xact_lock_shared(hashtextextended(?, 134))', self.cabinet + '|base')
                if self.quittee():
                    raise Stop('base134_migration')
            yield self
            self.cn.execute('COMMIT')
        except BaseException:
            try:
                self.cn.execute('ROLLBACK')
            except Exception:   # noqa: BLE001 — liaison coupée : l'erreur d'origine compte, pas celle-ci
                pass
            raise
        finally:
            self._dedans = False

    def exclusif(self):
        """Dans une transaction : plus aucune écriture de ce cabinet jusqu'à la fin (la base intégrée n'a déjà qu'un écrivain)."""
        if self.pg:
            self.x('SELECT pg_advisory_xact_lock(hashtextextended(?, 134))', self.cabinet + '|base')

    def quittee(self):
        return self.un('SELECT valeur FROM az134_schema WHERE cle=?', 'quittee:' + self.cabinet) is not None

    def quitter(self, pour):
        self.x('INSERT INTO az134_schema(cle,valeur) VALUES(?,?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur', 'quittee:' + self.cabinet, pour)

    def reprendre(self):
        self.x('DELETE FROM az134_schema WHERE cle=?', 'quittee:' + self.cabinet)

    def verrou(self, cle):
        """Dans une transaction : un seul à la fois sur ce dossier (la base intégrée n'a déjà qu'un écrivain)."""
        if self.pg:
            self.x('SELECT pg_advisory_xact_lock(hashtextextended(?, 134))', self.cabinet + '|' + cle)

    def heure(self):
        """Secondes, à l'horloge de la base : deux machines mal réglées ne se volent pas un travail."""
        if self.pg:
            return int(self.un('SELECT CAST(floor(extract(epoch FROM clock_timestamp())) AS BIGINT) AS h')['h'])
        return int(time.time())

    def fermer(self):
        try:
            self.cn.close()
        except Exception:   # noqa: BLE001
            pass

    close = fermer


# ------------------------------------------------------------------------------------------------ choix
def choix(desk):
    """Choix enregistré. Sans choix enregistré, c'est un site d'avant la 5.6.134 : base intégrée, jamais PostgreSQL supposé."""
    v = desk.settings(CHOIX, None)
    return dict(v) if isinstance(v, dict) and v.get('moteur') in MOTEURS else {'moteur': 'sqlite', 'etat': 'actif', 'origine': 'existante'}


def noter_choix(desk, valeur):
    desk.setting(CHOIX, {**valeur, 'le': desk.now()})


def decrit_par_installation(desk, env=None):
    """PostgreSQL préparé par l'installation du serveur (conteneur ou paquet) : réglages sans mot de passe, ou None."""
    env = os.environ if env is None else env
    hote = str(env.get('AXIORHUB_CONDUITE_PG_HOTE') or '').strip()
    if hote:
        return {'hote': hote, 'port': int(env.get('AXIORHUB_CONDUITE_PG_PORT') or 5432), 'base': env.get('AXIORHUB_CONDUITE_PG_BASE') or 'axiorhub_conduite',
                'utilisateur': env.get('AXIORHUB_CONDUITE_PG_UTILISATEUR') or 'axiorhub', 'liaison': 'interne',
                'secret': env.get('AXIORHUB_CONDUITE_PG_SECRET') or ''}
    chemin = Path(str(desk.c.get('_path') or '')).parent / 'conduite134.json' if desk.c.get('_path') else None
    try:
        v = json.loads(chemin.read_text(encoding='utf-8')) if chemin and chemin.is_file() else None
    except (OSError, ValueError):
        return None
    if isinstance(v, dict) and str(v.get('hote') or '').startswith('/'):         # prise locale de la machine : le système vérifie le compte
        return {'hote': str(v['hote']), 'port': int(v.get('port') or 5432), 'base': str(v.get('base') or ''), 'utilisateur': str(v.get('utilisateur') or ''),
                'liaison': 'locale', 'secret': ''}
    return None


def installer(desk, neuve, env=None):
    """Au premier démarrage de la 5.6.134 : un seul choix initial, écrit une fois pour toutes."""
    if desk.settings(CHOIX, None) is not None:
        return
    identite(desk)
    if not neuve:
        noter_choix(desk, {'moteur': 'sqlite', 'etat': 'actif', 'origine': 'existante'})
        return
    pg = decrit_par_installation(desk, env)
    noter_choix(desk, {'moteur': 'postgresql', 'etat': 'actif' if pg else 'a_regler', 'origine': 'neuve', **(pg or {})})
    if pg:                                               # rien à copier : les discussions s'y rangent dès la première
        from .fils134 import FILS
        desk.setting(FILS, {'moteur': 'postgresql', 'le': desk.now()})


def regler(desk, data):
    """Réglages saisis à l'écran, contrôlés, SANS les activer (voir ``essayer`` puis ``migration134.basculer``)."""
    hote, base, utilisateur = (str(data.get(k) or '').strip() for k in ('hote', 'base', 'utilisateur'))
    port = str(data.get('port') or '5432').strip()
    if not re.fullmatch(r'[A-Za-z0-9.:_-]{1,253}', hote) or not re.fullmatch(r'[A-Za-z0-9_-]{1,63}', base) or not re.fullmatch(r'[A-Za-z0-9_.@-]{1,63}', utilisateur) \
            or not port.isdigit() or not 1 <= int(port) <= 65535:
        raise Stop('base134_reglage')
    r = {'hote': hote, 'port': int(port), 'base': base, 'utilisateur': utilisateur, 'liaison': 'locale' if hote.lower() in LOCALES else 'chiffree', 'secret': ''}
    pem = str(data.get('certificat') or '').strip()
    if pem:
        if not pem.startswith('-----BEGIN CERTIFICATE-----') or not pem.endswith('-----END CERTIFICATE-----') or 'PRIVATE KEY' in pem or len(pem) > 60000:
            raise Stop('base134_certificat')
        from .vault567 import _private_write
        dossier = Path(desk.c['state_dir']) / SECRET[0]
        dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
        _private_write(dossier / 'autorite.pem', (pem + '\n').encode('ascii', 'strict'))
        r['certificat'] = True
    if data.get('mot_de_passe'):
        from .vault567 import write
        write(Path(desk.c['state_dir']).joinpath(*SECRET), data['mot_de_passe'])
    return r


def _mot_de_passe(desk, r):
    chemin = Path(r['secret']) if r.get('secret') else Path(desk.c['state_dir']).joinpath(*SECRET)
    if not chemin.is_file():
        return ''
    from .common import read_secret
    return read_secret(chemin)


def parametres(desk, r):
    """Paramètres de connexion. Toute adresse hors de la machine exige un certificat contrôlé ; le réseau interne ne vient que de l'installation."""
    hote = str(r.get('hote') or '')
    p = {'host': hote, 'port': int(r.get('port') or 5432), 'dbname': r.get('base') or '', 'user': r.get('utilisateur') or '', 'connect_timeout': 5,
         'application_name': 'AxiorHub conduite', 'client_encoding': 'utf8', 'keepalives': 1, 'keepalives_idle': 30, 'autocommit': True,
         'options': '-c lock_timeout=15000 -c timezone=UTC'}
    mdp = _mot_de_passe(desk, r)
    if mdp:
        p['password'] = mdp
    if hote.startswith('/'):
        return p
    if hote.lower() in LOCALES:
        p['sslmode'] = 'prefer'
    elif r.get('liaison') == 'interne' and (decrit_par_installation(desk) or {}).get('hote') == hote:
        p['sslmode'] = 'prefer'
    else:
        autorite = Path(desk.c['state_dir']) / SECRET[0] / 'autorite.pem'
        p.update(sslmode='verify-full', sslrootcert=str(autorite) if r.get('certificat') and autorite.is_file() else 'system')
    return p


# ------------------------------------------------------------------------------------------------ ouverture
def _pilote():
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as ex:
        raise Stop('base134_pilote_absent') from ex
    return psycopg, dict_row


def _code_de_panne(ex):
    """Code lisible d'une panne de base ; '' si l'erreur n'est pas une panne (défaut de programme : elle remonte telle quelle)."""
    if isinstance(ex, sqlite3.OperationalError):
        return 'base134_occupee' if 'locked' in str(ex).lower() or 'busy' in str(ex).lower() else ''
    if not type(ex).__module__.startswith('psycopg'):
        return ''
    etat, texte = str(getattr(ex, 'sqlstate', '') or ''), str(ex).lower()
    if etat.startswith('28') or etat == '3D000' or 'password authentication failed' in texte or 'no password supplied' in texte:
        return 'base134_acces_refuse'
    if etat == '42501':
        return 'base134_droits'
    if etat in ('55P03', '40P01', '40001'):
        return 'base134_occupee'
    if 'certificate' in texte or 'ssl' in texte or 'root.crt' in texte:
        return 'base134_certificat'
    if etat.startswith(('08', '57')) or type(ex).__name__ in ('OperationalError', 'InterfaceError', 'ConnectionTimeout', 'AdminShutdown'):
        return 'base134_indisponible'
    return ''


def panne(ex):
    """``Stop`` lisible qui garde l'erreur d'origine, ou None."""
    code = _code_de_panne(ex)
    return Stop(code) if code else None


def identite(desk):
    from .cabinet_profile5689 import cabinet_id
    return str(cabinet_id(desk))


def _connecter_pg(p, cabinet):
    psycopg, lignes = _pilote()
    try:
        return Base(psycopg.connect(row_factory=lignes, **p), True, cabinet)
    except psycopg.Error as ex:
        raise (panne(ex) or Stop('base134_indisponible')) from ex


def _connecter_sqlite(chemin, cabinet, wal=True):
    cn = sqlite3.connect(str(chemin), timeout=20, isolation_level=None, check_same_thread=False)
    cn.row_factory = sqlite3.Row
    if wal:
        cn.execute('PRAGMA journal_mode=WAL')
    return Base(cn, False, cabinet)


def ouvrir_postgresql(desk, r):
    return _connecter_pg(parametres(desk, r), identite(desk))


def ouvrir_sqlite(desk, chemin=None):
    return _connecter_sqlite(chemin or Path(desk.c['state_dir']) / FICHIER, identite(desk), chemin is None)


def ouvreur(desk):
    """Fonction qui rouvre la même base sans toucher à ``desk`` : pour le battement, qui vit dans un autre fil."""
    r, cabinet = choix(desk), identite(desk)
    if r['moteur'] == 'postgresql':
        p = parametres(desk, r)
        return lambda: _connecter_pg(p, cabinet)
    chemin = Path(desk.c['state_dir']) / FICHIER
    return lambda: _connecter_sqlite(chemin, cabinet)


def schema(b):
    """Tables créées si besoin ; une base écrite par une version plus récente est refusée, jamais abîmée."""
    try:
        r = b.un("SELECT valeur FROM az134_schema WHERE cle='version'")
    except Exception as ex:   # noqa: BLE001 — table absente : base neuve ; une vraie panne remonte
        if _code_de_panne(ex):
            raise
        r = None
    if r and int(r['valeur']) > VERSION:
        raise Stop('base134_plus_recente')
    if r and int(r['valeur']) == VERSION:
        return
    with b.transaction(libre=True):
        if b.pg:
            b.x('SELECT pg_advisory_xact_lock(134, 1)')      # un seul créateur sur tout le serveur, même pour deux cabinets
        for sql in SCHEMA:
            b.x(sql)
        b.x("INSERT INTO az134_schema(cle,valeur) VALUES('version',?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", str(VERSION))


def ouvrir(desk):
    """Base choisie, prête ; ``Stop`` lisible sinon. Jamais l'autre base à la place."""
    if en_migration(desk):
        raise Stop('base134_migration')
    b = ouvrir_choix(desk, choix(desk))
    try:
        if b.quittee():                                  # changement terminé entre la lecture du choix et l'ouverture : on suit le nouveau choix
            b.fermer()
            b = ouvrir_choix(desk, choix(desk))
            if b.quittee():                              # toujours la base choisie (sauvegarde restaurée) : elle reprend son service
                with b.transaction(libre=True):
                    b.reprendre()
    except BaseException:
        b.fermer()
        raise
    return b


def en_migration(desk):
    v = desk.settings(MIGRATION, 0)
    return isinstance(v, (int, float)) and 0 <= time.time() - v < 3600


def ouvrir_choix(desk, r):
    if r['moteur'] == 'postgresql':
        if r.get('etat') != 'actif':
            raise Stop('base134_a_regler')
        b = ouvrir_postgresql(desk, r)
    else:
        b = ouvrir_sqlite(desk)
    try:
        schema(b)
    except BaseException as ex:
        b.fermer()
        arret = panne(ex)
        if arret:
            raise arret from ex
        raise
    return b


_PANNES = {}


def oublier_panne(desk):
    _PANNES.pop(str(desk.c['state_dir']), None)


@contextmanager
def base(desk, vite=False):
    """``with base(desk) as b`` : ouvre, traduit les pannes, ferme. ``vite`` (pages) : une base qui vient de ne pas répondre n'est pas rappelée
    pendant une minute, pour ne pas ralentir chaque page ; la panne reste dite."""
    cle = str(desk.c['state_dir'])
    if vite and time.monotonic() - _PANNES.get(cle, -1e9) < 60:
        raise Stop('base134_indisponible')
    try:
        b = ouvrir(desk)
    except Stop as ex:
        if str(ex) == 'base134_indisponible':
            _PANNES[cle] = time.monotonic()
        raise
    _PANNES.pop(cle, None)
    try:
        yield b
    except Stop:
        raise
    except Exception as ex:   # noqa: BLE001
        arret = panne(ex)
        if arret:
            raise arret from ex
        raise
    finally:
        b.fermer()


def essayer(desk, r):
    """Essai complet : connexion, UTF-8, droit de créer, transaction annulée. Rien n'est gardé."""
    b = ouvrir_postgresql(desk, r)
    try:
        v = b.un('SHOW server_version')
        codage = b.un('SHOW server_encoding')
        if str(list(codage.values())[0]).upper() not in ('UTF8', 'UTF-8'):
            raise Stop('base134_encodage')
        try:
            with b.transaction(libre=True):
                b.x('CREATE TABLE az134_essai_acces(v TEXT)')
                b.x('INSERT INTO az134_essai_acces(v) VALUES(?)', 'é')
                if b.un('SELECT v FROM az134_essai_acces')['v'] != 'é':
                    raise Stop('base134_encodage')
                raise _Annuler()
        except _Annuler:
            pass
        chiffree = bool(getattr(getattr(b.cn, 'pgconn', None), 'ssl_in_use', False))
        return {'ok': True, 'version': str(list(v.values())[0]), 'chiffree': chiffree}
    except Stop:
        raise
    except Exception as ex:   # noqa: BLE001
        arret = panne(ex)
        if arret:
            raise arret from ex
        raise
    finally:
        b.fermer()


class _Annuler(Exception):
    pass


def etat(desk, vite=False):
    """Pour l'écran : quel moteur, s'il répond, et sinon pourquoi."""
    r = choix(desk)
    out = {'moteur': r['moteur'], 'libelle': MOTEURS[r['moteur']], 'hote': r.get('hote', ''), 'port': r.get('port', 5432), 'base': r.get('base', ''),
           'utilisateur': r.get('utilisateur', ''), 'liaison': r.get('liaison', ''), 'ok': True, 'code': '', 'message': ''}
    try:
        with base(desk, vite) as b:
            b.un('SELECT 1 AS v')
    except Stop as ex:
        code = str(ex).split(':')[0]
        out.update(ok=False, code=code, message=MESSAGES.get(code, code))
    return out

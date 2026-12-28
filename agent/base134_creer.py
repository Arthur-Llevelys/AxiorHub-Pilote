"""5.6.134 : « Préparer la base pour moi » — AxiorHub crée lui-même sa base PostgreSQL et son utilisateur.

L'administrateur donne une fois le compte d'administration de SON serveur PostgreSQL (sur cet ordinateur ou ailleurs). Ce mot de passe sert à
cette seule opération : il n'est ni rangé, ni journalisé, ni renvoyé à l'écran. L'utilisateur créé pour AxiorHub n'a aucun droit d'administration ;
son mot de passe est tiré au hasard et rangé dans le coffre par ``base134.regler``. Rien n'est jamais supprimé ni remplacé : une base ou un
utilisateur du même nom qui n'est pas à ce cabinet fait tout arrêter. Relancer après une coupure reprend là où l'on en était.
Appelé par ``conduite_web134`` (geste ``base-creer``), avant l'essai de connexion et la bascule ordinaires."""
import hashlib
import secrets
import socket

from . import base134 as B
from .common import Stop

PORTS = (5432, 5433)


def detecter(ports=PORTS, delai=0.3):
    """Port d'un PostgreSQL qui répond sur cet ordinateur, ou 0 : la question « acceptez-vous le chiffrement ? », sans compte ni donnée."""
    for port in ports:
        try:
            with socket.create_connection(('127.0.0.1', port), delai) as s:
                s.settimeout(delai)
                s.sendall(b'\x00\x00\x00\x08\x04\xd2\x16\x2f')
                if s.recv(1) in (b'S', b'N'):
                    return port
        except OSError:
            continue
    return 0


def nom(desk):
    """Même nom à chaque essai pour ce cabinet, différent d'un cabinet à l'autre sur un serveur partagé."""
    return 'axiorhub_' + hashlib.sha256(B.identite(desk).encode('utf-8')).hexdigest()[:10]


def creer(desk, data):
    """Crée l'utilisateur et la base ; rend les réglages complets, à essayer puis à activer par le chemin ordinaire."""
    psycopg, _ = B._pilote()
    from psycopg import sql
    admin, secret_admin = str(data.get('admin') or 'postgres').strip(), str(data.get('admin_mot_de_passe') or '')
    n, marque = nom(desk), 'AxiorHub Pilote ' + nom(desk)
    acces = {'hote': data.get('hote'), 'port': data.get('port'), 'certificat': data.get('certificat')}
    p = B.parametres(desk, B.regler(desk, {**acces, 'base': 'postgres', 'utilisateur': admin}))
    p.pop('password', None)                                  # jamais le mot de passe d'une base réglée auparavant
    if secret_admin:
        p['password'] = secret_admin
    mdp, ident = secrets.token_urlsafe(32), sql.Identifier(n)
    b = B._connecter_pg(p, B.identite(desk))
    try:
        cn = b.cn
        chiffre = cn.pgconn.encrypt_password(mdp.encode('ascii'), n.encode('ascii'), b'scram-sha-256').decode('ascii')   # jamais en clair au journal du serveur
        r = b.un("SELECT shobj_description(oid,'pg_authid') AS marque, rolsuper AS chef FROM pg_roles WHERE rolname=?", n)
        if r and (r['marque'] != marque or r['chef']):
            raise Stop('base134_nom_pris')
        with cn.transaction():
            cn.execute(sql.SQL('{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}').format(sql.SQL('ALTER' if r else 'CREATE'), ident, sql.Literal(chiffre)))
            cn.execute(sql.SQL('COMMENT ON ROLE {} IS {}').format(ident, sql.Literal(marque)))
        d = b.un('SELECT pg_get_userbyid(datdba) AS maitre, pg_encoding_to_char(encoding) AS codage FROM pg_database WHERE datname=?', n)
        if d and d['maitre'] != n:
            raise Stop('base134_nom_pris')
        if d and d['codage'] != 'UTF8':
            raise Stop('base134_encodage')
        if not d:
            if not b.un('SELECT rolsuper AS chef FROM pg_roles WHERE rolname=current_user')['chef']:
                cn.execute(sql.SQL('GRANT {} TO CURRENT_USER').format(ident))       # serveur loué : le compte d'administration n'y est pas tout-puissant
            cn.execute(sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8' TEMPLATE template0").format(ident, ident))
        cn.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(ident))
    except psycopg.Error as ex:
        if str(getattr(ex, 'sqlstate', '') or '') == '42501':
            raise Stop('base134_creer_droits') from ex
        arret = B.panne(ex)
        if arret:
            raise arret from ex
        raise
    finally:
        b.fermer()
    return {**acces, 'base': n, 'utilisateur': n, 'mot_de_passe': mdp}

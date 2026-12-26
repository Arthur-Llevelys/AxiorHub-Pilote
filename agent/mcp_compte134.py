"""5.6.134 (lot MCP) : connexion par compte d'un connecteur personnel, si le serveur la propose.

Même parcours que ``oauth_mcp5697`` (découverte RFC 9728 et 8414, PKCE S256, état à usage unique lié au compte et à la session, jetons au
coffre), sans fiche du catalogue : le site où l'avocat se connectera est montré et confirmé AVANT d'y aller, et toutes les adresses du
parcours doivent rester sur ce site ou sur celui du connecteur. AxiorHub ne voit jamais le mot de passe."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import secrets
from urllib.parse import urlencode, urlsplit

from .common import Stop, read_secret

ETAT = 'connecteurs134:etat:'
RETOUR = '/api440/m56134/mcp/compte/retour'
MESSAGES = {
    'compte134_absent': 'Ce service ne propose pas de connexion par compte. Choisissez une clé.',
    'compte134_site': 'La page de connexion annoncée n’appartient pas au site confirmé. La connexion est arrêtée.',
    'compte134_change': 'Le site de connexion a changé depuis l’affichage. Recommencez.',
    'compte134_illisible': 'La réponse du service de connexion n’est pas lisible.',
    'compte134_incomplet': 'Ce service ne propose pas une connexion assez sûre. Choisissez une clé.',
    'compte134_inscription': 'Ce service n’accepte pas AxiorHub sans inscription préalable. Choisissez une clé.',
    'compte134_retour': 'Cette connexion a expiré, ou elle a été demandée ailleurs. Recommencez.',
    'compte134_refuse': 'Vous avez refusé la connexion, ou le service l’a refusée. Rien n’est enregistré.',
    'compte134_adresse': 'La connexion par compte demande un accès à AxiorHub en https, ou l’application installée sur votre poste.',
    'compte134_reconnecter': 'La connexion à votre compte a expiré. Connectez-vous de nouveau dans « Mes connecteurs ».',
}


def _now():
    return datetime.now(timezone.utc)


def transport(config, methode, url, donnees=None, en_json=False):
    """Transport réel : adresse vérifiée à chaque requête, aucune redirection, réponse JSON bornée."""
    from .mcp_perso134 import Client
    from .oauth_mcp5697 import _origine
    corps, entetes = None, {'Accept': 'application/json'}
    if donnees is not None:
        corps = (json.dumps(donnees) if en_json else urlencode(donnees)).encode()
        entetes['Content-Type'] = 'application/json' if en_json else 'application/x-www-form-urlencoded'
    try:
        rep = json.loads(Client(config, _origine(url)).request(methode, url, corps, entetes, 200_000))
    except (ValueError, UnicodeError):
        raise Stop('compte134_illisible') from None
    if not isinstance(rep, dict):
        raise Stop('compte134_illisible')
    return rep


APPEL = transport                         # point d'injection des essais


def _premier(config, urls):
    """Premier document trouvé ; une adresse absente (404) passe à la suivante, toute autre panne est dite."""
    for url in urls:
        try:
            return APPEL(config, 'GET', url)
        except Stop as ex:
            if str(ex).split(':')[0] not in ('http_404', 'http_400', 'http_401', 'http_403', 'http_405', 'compte134_illisible'):
                raise
    return None


def decouvrir(config, url):
    """``{serveur, ressource, portees, authorization_endpoint, token_endpoint, registration_endpoint}`` ; aucune donnée ne part."""
    from .oauth_mcp5697 import _bien_connu, _origine
    ressource, base = url.rstrip('/'), _origine(url)
    prm = _premier(config, dict.fromkeys((_bien_connu(ressource, 'oauth-protected-resource'), _bien_connu(base, 'oauth-protected-resource')))) or {}
    annonce = str(prm.get('resource') or ressource).rstrip('/')
    if _origine(annonce) != base:
        raise Stop('compte134_site')
    serveurs = [s for s in prm.get('authorization_servers') or [] if isinstance(s, str)] or [base]
    serveur = serveurs[0].rstrip('/')
    _origine(serveur)
    meta = _premier(config, (_bien_connu(serveur, 'oauth-authorization-server'), _bien_connu(serveur, 'openid-configuration'), serveur + '/.well-known/openid-configuration'))
    if not meta:
        raise Stop('compte134_absent')
    if str(meta.get('issuer') or '').rstrip('/') != serveur:
        raise Stop('compte134_site')
    if 'S256' not in (meta.get('code_challenge_methods_supported') or []):
        raise Stop('compte134_incomplet')
    permis, out = {base, _origine(serveur)}, {'serveur': serveur, 'ressource': annonce, 'portees': [str(s)[:100] for s in prm.get('scopes_supported') or [] if isinstance(s, str)][:20]}
    for cle in ('authorization_endpoint', 'token_endpoint', 'registration_endpoint'):
        v = str(meta.get(cle) or '')
        if v and _origine(v) not in permis:
            raise Stop('compte134_site')
        if not v and cle != 'registration_endpoint':
            raise Stop('compte134_incomplet')
        out[cle] = v
    return out


def _sien(desk, acteur, ident):
    from . import mcp_perso134 as P
    P._peut_ajouter(desk, acteur)
    f = P.lire(desk, acteur, ident, True)
    if f['acces'] != 'compte':
        raise Stop('compte134_absent')
    return f


def preparer(desk, acteur, ident):
    """Site où la personne se connectera, à confirmer."""
    f = _sien(desk, acteur, ident)
    site = urlsplit(decouvrir(desk.c, f['url'])['serveur']).hostname
    return {'site': site, 'message': 'Vous allez vous connecter sur le site « %s ». Est-ce bien le service attendu ?' % site}


def demarrer(desk, acteur, session, ident, site, base):
    from . import mcp_perso134 as P
    from .adaptateurs5652 import pkce_pair
    f = _sien(desk, acteur, ident)
    retour = base.rstrip('/') + RETOUR
    parts = urlsplit(retour)
    if parts.scheme != 'https' and not (parts.scheme == 'http' and parts.hostname in ('127.0.0.1', 'localhost', '::1')):   # RFC 8252 § 7.3 : application du poste
        raise Stop('compte134_adresse')
    meta = decouvrir(desk.c, f['url'])
    if urlsplit(meta['serveur']).hostname != str(site or ''):
        raise Stop('compte134_change')
    client = (f['compte'] or {}).get('client') or {}
    if client.get('serveur') != meta['serveur'] or client.get('retour') != retour or not client.get('id'):
        if not meta['registration_endpoint']:
            raise Stop('compte134_inscription')
        rep = APPEL(desk.c, 'POST', meta['registration_endpoint'], {'client_name': 'AxiorHub Pilote', 'redirect_uris': [retour], 'response_types': ['code'],
                                                                    'grant_types': ['authorization_code', 'refresh_token'], 'token_endpoint_auth_method': 'none'}, True)
        ident_client = str(rep.get('client_id') or '')
        if not ident_client or len(ident_client) > 300 or rep.get('client_secret'):
            raise Stop('compte134_inscription')
        client = {'id': ident_client, 'serveur': meta['serveur'], 'retour': retour}
        P._ecrire(desk, f['id'], compte={**f['compte'], 'client': client})
    verifieur, defi = pkce_pair()
    etat = secrets.token_urlsafe(32)
    for r in desk.db.execute('SELECT key,value FROM settings WHERE key LIKE ?', (ETAT + '%',)).fetchall():
        if json.loads(r[1]).get('cree', '') < (_now() - timedelta(minutes=10)).isoformat():
            desk.db.execute('DELETE FROM settings WHERE key=?', (r[0],))
    desk.setting(ETAT + hashlib.sha256(etat.encode()).hexdigest(), {'connecteur': f['id'], 'owner': acteur[0], 'session': session, 'verifieur': verifieur, 'client': client,
                                                                   'jeton': meta['token_endpoint'], 'ressource': meta['ressource'], 'url': f['url'], 'cree': _now().isoformat()})
    q = {'response_type': 'code', 'client_id': client['id'], 'redirect_uri': retour, 'state': etat, 'code_challenge': defi, 'code_challenge_method': 'S256',
         'resource': meta['ressource'], **({'scope': ' '.join(meta['portees'])} if meta['portees'] else {})}
    desk.audit('connecteur134_compte_demande', {'connecteur': f['id'], 'site': site, 'par': acteur[0]})
    return {'url': meta['authorization_endpoint'] + ('&' if '?' in meta['authorization_endpoint'] else '?') + urlencode(q)}


def _garder(desk, ident, compte, rep, champs):
    from . import mcp_perso134 as P
    from .vault567 import write
    jeton = str(rep.get('access_token') or '')
    if not jeton or len(jeton) > 4096 or str(rep.get('token_type') or 'bearer').lower() != 'bearer':
        raise Stop('compte134_illisible')
    write(P._coffre(desk, ident), jeton)
    if rep.get('refresh_token'):
        write(P._coffre(desk, ident, 'renouvellement'), str(rep['refresh_token']))
    try:
        duree = max(60, int(rep.get('expires_in') or 3600))
    except (TypeError, ValueError):
        duree = 3600
    P._ecrire(desk, ident, compte={**compte, 'expire': (_now() + timedelta(seconds=duree - 60)).isoformat()}, **champs)


def terminer(desk, acteur, session, args):
    """Retour du service : état à usage unique, même personne, même session, même adresse de connecteur."""
    from . import mcp_perso134 as P
    cle = ETAT + hashlib.sha256(str(args.get('state') or '').encode()).hexdigest()
    rec = desk.settings(cle, None)
    if rec:
        desk.db.execute('DELETE FROM settings WHERE key=?', (cle,))
        desk.db.commit()
    if not rec or rec['cree'] < (_now() - timedelta(minutes=10)).isoformat() or rec['owner'] != acteur[0] or not session or rec['session'] != session:
        raise Stop('compte134_retour')
    f = _sien(desk, acteur, rec['connecteur'])
    if f['url'] != rec['url']:
        raise Stop('compte134_retour')
    if args.get('error'):
        raise Stop('compte134_refuse')
    code = str(args.get('code') or '')
    if not 1 <= len(code) <= 2000:
        raise Stop('compte134_retour')
    rep = APPEL(desk.c, 'POST', rec['jeton'], {'grant_type': 'authorization_code', 'code': code, 'redirect_uri': rec['client']['retour'], 'client_id': rec['client']['id'],
                                               'code_verifier': rec['verifieur'], 'resource': rec['ressource']})
    _garder(desk, f['id'], {'client': rec['client'], 'jeton': rec['jeton'], 'ressource': rec['ressource']}, rep, {'etat': 'a_essayer', 'motif': ''})
    desk.audit('connecteur134_compte_connecte', {'connecteur': f['id'], 'hote': f['hote'], 'par': acteur[0]})
    return f['id']


def a_jour(desk, fiche):
    """Jeton renouvelé s'il expire ; un renouvellement refusé demande une nouvelle connexion."""
    from . import mcp_perso134 as P
    compte = fiche['compte'] or {}
    if not P.a_une_cle(desk, fiche['id']):
        raise Stop('compte134_a_connecter')
    if str(compte.get('expire') or '') > _now().isoformat():
        return
    chemin = P._coffre(desk, fiche['id'], 'renouvellement')
    if not chemin.is_file() or not compte.get('jeton'):
        raise Stop('compte134_reconnecter')
    try:
        rep = APPEL(desk.c, 'POST', compte['jeton'], {'grant_type': 'refresh_token', 'refresh_token': read_secret(str(chemin)), 'client_id': compte['client']['id'],
                                                      'resource': compte.get('ressource', '')})
    except Stop as ex:
        if str(ex).split(':')[0] in ('http_400', 'http_401', 'http_403'):
            raise Stop('compte134_reconnecter') from None
        raise
    _garder(desk, fiche['id'], compte, rep, {})

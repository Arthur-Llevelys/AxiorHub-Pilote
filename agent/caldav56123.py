"""5.6.123 : agendas CalDAV de tout fournisseur — iCloud, Fastmail, mailbox.org, Nextcloud, Radicale, Baïkal, SOGo, Zimbra, Synology…

Demande de l'avocat (17 décembre 2026) : « que l'utilisateur puisse renseigner n'importe quelle adresse CalDAV (avec identifiant et mot de
passe le cas échéant) et pas seulement une adresse CalDAV Nextcloud ». Jusqu'ici, la découverte automatique des agendas (``nextcloud_agenda56120``)
n'acceptait qu'un serveur se présentant comme Nextcloud ; la saisie manuelle « Autre CalDAV » exigeait l'adresse exacte de chaque agenda.

Déroulé (Paramètres › Connexions › Agendas CalDAV, chaque personne pour elle-même) :

1. **Fournisseur** choisi (adresse de départ préremplie : iCloud, Fastmail, mailbox.org) ou **adresse** du serveur saisie ; identifiant et
   mot de passe (de préférence un mot de passe d'application) ;
2. **Découverte** (RFC 6764 et 4791) : l'adresse saisie si elle porte un chemin, puis ``/.well-known/caldav`` (redirections suivies, trois au
   plus), puis la racine du serveur → ``current-user-principal`` → ``calendar-home-set`` → agendas (nom, composants, droit d'écriture) ;
3. **Choix** des agendas : chaque agenda coché devient une cible « caldav » de la personne (``calendar568.save_target`` : adresse vérifiée,
   secret au coffre), lue et alimentée comme les autres (``calendriers5697``) ;
4. **Déconnecter** (demande expresse) : cibles désactivées (jamais supprimées), mot de passe retiré du coffre d'AxiorHub.

Garde-fous :

- HTTPS obligatoire ; HTTP admis pour un serveur installé sur cette machine seulement (``localhost``, ``127.0.0.0/8``, ``::1``) ;
- jamais d'identifiant dans l'adresse, ni paramètre, ni fragment, ni ``..`` ;
- l'identifiant et le mot de passe ne partent que vers l'hôte saisi ou un hôte du même domaine (iCloud répond depuis ``pNN-caldav.icloud.com``) ;
  un autre domaine désigné par le serveur est refusé avant tout envoi ;
- mode local strict : seuls un serveur de cette machine et le Nextcloud du cabinet restent joignables ;
- mot de passe au coffre (``vault/caldav56123/<compte>``), jamais en base, au journal, dans une réponse ni dans la page ;
- aucune donnée de dossier pendant la découverte ; ``TRANSPORT`` (tests) remplace le réseau : appelable (méthode, url, en-têtes, corps) →
  (statut, en-têtes, octets).

Adresses de départ vérifiées le 2026-12-17 : Fastmail (``https://caldav.fastmail.com/``, page « Server names and ports » de l'aide Fastmail),
mailbox.org (``https://dav.mailbox.org/``, base de connaissances mailbox.org), iCloud (``https://caldav.icloud.com/``, mot de passe pour app
créé sur account.apple.com).
"""
import base64
from datetime import datetime, timezone
import ipaddress
import json
from pathlib import Path
import re
import secrets
from urllib.parse import unquote, urljoin, urlsplit

from .common import Stop
from . import nextcloud_agenda56120 as nc

TRANSPORT = None
AGENT = 'AxiorHub Pilote (agenda CalDAV)'
REDIRECTIONS = 3
D, C = '{DAV:}', '{urn:ietf:params:xml:ns:caldav}'
FOURNISSEURS = (
    ('icloud', 'iCloud (Apple)', 'https://caldav.icloud.com',
     'Identifiant : l’adresse de votre compte Apple. Mot de passe : un « mot de passe pour app » créé sur account.apple.com '
     '(Connexion et sécurité) ; votre mot de passe Apple n’est pas accepté.'),
    ('fastmail', 'Fastmail', 'https://caldav.fastmail.com',
     'Identifiant : votre adresse Fastmail complète. Mot de passe : un mot de passe d’application avec accès CalDAV '
     '(Réglages › Confidentialité et sécurité) ; le mot de passe habituel n’est pas accepté.'),
    ('mailbox_org', 'mailbox.org', 'https://dav.mailbox.org',
     'Identifiant : votre adresse mailbox.org. Mot de passe : celui du compte, ou un mot de passe d’application si la double '
     'authentification est active.'),
    ('autre', 'Autre serveur (Nextcloud, Radicale, Baïkal, SOGo, Zimbra, Synology…)', '',
     'Indiquez l’adresse du serveur (par exemple https://agenda.exemple.fr) ; AxiorHub trouve vos agendas. Un serveur installé sur cet '
     'ordinateur peut être joint en http://localhost.'),
)
LIBELLES = {f[0]: f[1] for f in FOURNISSEURS}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS caldav56123_comptes(id TEXT PRIMARY KEY, owner TEXT NOT NULL, fournisseur TEXT NOT NULL, base TEXT NOT NULL,
  utilisateur TEXT NOT NULL, agendas TEXT NOT NULL DEFAULT '[]', cibles TEXT NOT NULL DEFAULT '[]', etat TEXT NOT NULL, cree TEXT NOT NULL,
  maj TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS caldav56123_comptes_owner ON caldav56123_comptes(owner, etat);
'''
ETATS = {'actif': 'Relié', 'deconnecte': 'Déconnecté'}
MESSAGES = {
    'caldav56123_adresse_invalide': 'Adresse du serveur non reconnue : indiquez-la sous la forme https://agenda.exemple.fr (sans identifiant ni '
                                    'mot de passe dans l’adresse).',
    'caldav56123_adresse_requise': 'Indiquez l’adresse du serveur CalDAV, ou choisissez un fournisseur.',
    'caldav56123_fournisseur_inconnu': 'Fournisseur non proposé : choisissez « Autre serveur » et indiquez son adresse.',
    'caldav56123_https_obligatoire': 'Le serveur doit être joint en HTTPS : le mot de passe ne circule jamais en clair (HTTP n’est admis que '
                                     'pour un serveur installé sur cet ordinateur).',
    'caldav56123_identifiant_invalide': 'Indiquez l’identifiant du compte (souvent votre adresse électronique).',
    'caldav56123_mot_de_passe_requis': 'Indiquez le mot de passe (de préférence un mot de passe d’application).',
    'caldav56123_refuse': 'Le serveur a refusé l’identifiant ou le mot de passe. Certains fournisseurs (iCloud, Fastmail) exigent un mot de '
                          'passe d’application.',
    'caldav56123_caldav_absent': 'Aucun agenda trouvé à cette adresse. Vérifiez l’adresse CalDAV indiquée par votre fournisseur (elle diffère '
                                 'souvent de celle de la messagerie en ligne).',
    'caldav56123_autre_domaine': 'Le serveur a désigné une adresse d’un autre domaine : connexion refusée par prudence, l’identifiant et le mot '
                                 'de passe n’ont pas été envoyés.',
    'caldav56123_injoignable': 'Serveur injoignable pour le moment : vérifiez l’adresse ou réessayez plus tard.',
    'caldav56123_mode_local_strict': 'Mode local strict : seuls un serveur installé sur cet ordinateur et le Nextcloud du cabinet sont joignables.',
    'caldav56123_compte_absent': 'Compte d’agenda non relié.',
    'caldav56123_agenda_inconnu': 'Agenda non proposé par ce compte : relisez la liste.',
    'caldav56123_aucun_agenda': 'Cochez au moins un agenda.',
}


def ensure_schema(desk):
    desk.db.executescript(SCHEMA)


def message(code):
    return MESSAGES.get(code, '')


def _iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ------------------------------------------------------------------------------------------------ adresses
def boucle(hote):
    """Vrai pour un hôte de cette machine : ``localhost``, ``127.0.0.0/8``, ``::1``."""
    h = str(hote or '').lower().strip('[]')
    if h == 'localhost':
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _origine(url):
    p = urlsplit(url)
    return '%s://%s' % (p.scheme, p.netloc.lower())


def _domaine(hote):
    """Domaine enregistrable approché (deux derniers libellés, trois pour ``co.uk``, ``com.au``…) ; l'hôte lui-même pour une adresse IP."""
    h = str(hote or '').lower().strip('[]').rstrip('.')
    try:
        ipaddress.ip_address(h)
        return h
    except ValueError:
        pass
    parts = h.split('.')
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ('co', 'com', 'org', 'net', 'gouv', 'gov', 'ac', 'edu'):
        return '.'.join(parts[-3:])
    return '.'.join(parts[-2:])


def _controler(url):
    """Refus d'une adresse : schéma (HTTPS, ou HTTP pour cette machine), identifiant, paramètres, fragment, ``..``."""
    p = urlsplit(url)
    try:
        p.port
    except ValueError:
        raise Stop('caldav56123_adresse_invalide') from None
    if p.scheme == 'http' and not boucle(p.hostname):
        raise Stop('caldav56123_https_obligatoire')
    if p.scheme not in ('https', 'http') or not p.hostname or p.username or p.password or p.query or p.fragment or \
            '..' in unquote(p.path).split('/'):
        raise Stop('caldav56123_adresse_invalide')
    return p


def normaliser(texte):
    """``https://hôte[:port][/chemin]`` ; sans schéma : ``https://`` (``http://`` pour ``localhost`` et ``127.0.0.1``)."""
    valeur = str(texte or '').strip()
    if not valeur or len(valeur) > 400 or any(ord(c) < 33 for c in valeur):
        raise Stop('caldav56123_adresse_invalide')
    if '://' not in valeur:
        hote = re.split(r'[/:]', valeur.split('@')[-1], 1)[0]
        valeur = ('http://' if boucle(hote) else 'https://') + valeur
    p = _controler(valeur)
    if not re.fullmatch(r'[a-z0-9.-]{1,253}|[0-9a-f:]{2,39}', p.hostname.lower()):
        raise Stop('caldav56123_adresse_invalide')
    return '%s://%s%s' % (p.scheme, p.netloc.lower(), p.path.rstrip('/'))


def adresse_de(fournisseur, adresse):
    """Adresse saisie, sinon adresse de départ du fournisseur choisi."""
    if fournisseur not in LIBELLES:
        raise Stop('caldav56123_fournisseur_inconnu')
    if str(adresse or '').strip():
        return normaliser(adresse)
    depart = next(f[2] for f in FOURNISSEURS if f[0] == fournisseur)
    if not depart:
        raise Stop('caldav56123_adresse_requise')
    return normaliser(depart)


def _admise(depart, url):
    """Adresse désignée par le serveur : même règles de forme, et hôte saisi ou hôte du même domaine (jamais un autre domaine)."""
    p = _controler(url)
    q = urlsplit(depart)
    if p.hostname.lower() != q.hostname.lower() and _domaine(p.hostname) != _domaine(q.hostname):
        raise Stop('caldav56123_autre_domaine')
    if p.scheme == 'http' and _origine(url) != _origine(depart):
        raise Stop('caldav56123_https_obligatoire')
    return url


def _nextcloud_du_cabinet(desk, hote):
    base = str((getattr(desk, 'c', None) or {}).get('nextcloud', {}).get('url') or '')
    return bool(base) and urlsplit(base).hostname and urlsplit(base).hostname.lower() == str(hote or '').lower()


def _exiger(desk, url):
    """Mode local strict : cette machine et le Nextcloud du cabinet seulement ; puis la politique des données (outil ``connexion_compte``)."""
    hote = urlsplit(url).hostname
    if not boucle(hote) and not _nextcloud_du_cabinet(desk, hote):
        try:
            from .selection_sources5697 import local_strict
            strict = local_strict(desk)
        except Exception:   # noqa: BLE001 — réglage illisible : prudence
            strict = True
        if strict:
            raise Stop('caldav56123_mode_local_strict')
    nc._exiger(desk)


# ------------------------------------------------------------------------------------------------ transport
def _requete(desk, methode, url, compte, corps=None, profondeur='0'):
    _controler(url)
    _exiger(desk, url)
    head = {'User-Agent': AGENT, 'Accept-Language': 'fr', 'Depth': profondeur, 'Content-Type': 'application/xml; charset=utf-8',
            'Authorization': 'Basic ' + base64.b64encode(('%s:%s' % compte).encode('utf-8')).decode('ascii')}
    if TRANSPORT is not None:
        return TRANSPORT(methode, url, dict(head), corps)
    try:
        return nc._reel(methode, url, head, corps)
    except Stop:
        raise Stop('caldav56123_injoignable') from None


def _propfind(desk, url, corps, compte, profondeur='0'):
    """PROPFIND ; redirections suivies (trois au plus), chacune contrôlée AVANT d'y renvoyer l'identifiant. Rend (statut, octets, url finale)."""
    depart = url
    for _ in range(REDIRECTIONS + 1):
        statut, entetes, brut = _requete(desk, 'PROPFIND', url, compte, corps.encode('utf-8'), profondeur)
        if statut not in (301, 302, 303, 307, 308):
            return statut, brut, url
        loc = {str(k).lower(): v for k, v in (entetes or {}).items()}.get('location', '')
        if not loc:
            return statut, brut, url
        url = _admise(depart, urljoin(url, loc))
    raise Stop('caldav56123_caldav_absent')


def _xml(brut):
    from .common import xml_bytes
    try:
        return xml_bytes(brut)
    except Stop:
        raise Stop('caldav56123_caldav_absent') from None


def _href(root, chemin):
    for r in root.iter(D + 'response'):
        for ps in r.findall(D + 'propstat'):
            if ' 200 ' not in ps.findtext(D + 'status', ''):
                continue
            h = ps.find('.//' + chemin + '/' + D + 'href')
            if h is not None and (h.text or '').strip():
                return h.text.strip()
    return ''


PRINCIPAL = '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>'
MAISON = '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop><c:calendar-home-set/></d:prop></d:propfind>'
LISTE = ('<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/"><d:prop><d:displayname/>'
         '<d:resourcetype/><c:supported-calendar-component-set/><d:current-user-privilege-set/><a:calendar-color/></d:prop></d:propfind>')


def decouvrir(desk, adresse, compte):
    """Agendas du compte : ``[{'nom', 'url', 'composants', 'ecriture', 'couleur'}]`` (agendas d'événements d'abord)."""
    depart = normaliser(adresse)
    origine = _origine(depart)
    essais = ([depart + '/'] if urlsplit(depart).path not in ('', '/') else []) + [origine + '/.well-known/caldav', origine + '/']
    principal, refus = '', False
    for url in essais:
        try:
            statut, brut, finale = _propfind(desk, url, PRINCIPAL, compte)
        except Stop as ex:
            if str(ex) in ('caldav56123_autre_domaine', 'caldav56123_https_obligatoire', 'caldav56123_mode_local_strict', 'caldav56123_injoignable'):
                raise
            continue
        if statut in (401, 403):
            refus = True
            continue
        if statut == 207:
            try:
                href = _href(_xml(brut), D + 'current-user-principal')
            except Stop:
                href = ''
            if href:
                principal = _admise(depart, urljoin(finale, href))
                break
    if not principal:
        raise Stop('caldav56123_refuse' if refus else 'caldav56123_caldav_absent')
    statut, brut, finale = _propfind(desk, principal, MAISON, compte)
    if statut in (401, 403):
        raise Stop('caldav56123_refuse')
    if statut != 207:
        raise Stop('caldav56123_caldav_absent')
    href = _href(_xml(brut), C + 'calendar-home-set')
    if not href:
        raise Stop('caldav56123_caldav_absent')
    maison = _admise(depart, urljoin(finale, href)).rstrip('/') + '/'
    statut, brut, finale = _propfind(desk, maison, LISTE, compte, '1')
    if statut in (401, 403):
        raise Stop('caldav56123_refuse')
    if statut != 207:
        raise Stop('caldav56123_caldav_absent')
    out = []
    for r in _xml(brut).iter(D + 'response'):
        href = (r.findtext(D + 'href') or '').strip()
        for ps in r.findall(D + 'propstat'):
            if ' 200 ' not in ps.findtext(D + 'status', ''):
                continue
            prop = ps.find(D + 'prop')
            if prop is None or prop.find('.//' + C + 'calendar') is None:
                continue
            try:
                url = _admise(depart, urljoin(maison, href)).rstrip('/') + '/'
            except Stop:
                continue
            if _origine(url) != _origine(maison) or not url.startswith(maison) or url == maison:
                continue
            comps = sorted({x.get('name', '').upper() for x in prop.iter(C + 'comp')}) or ['VEVENT', 'VTODO']
            privs = {p.tag for priv in prop.iter(D + 'privilege') for p in priv}
            ecriture = bool(privs & {D + 'write', D + 'write-content', D + 'all'}) or not privs
            nom = (prop.findtext(D + 'displayname') or '').strip() or unquote(url.rstrip('/').rsplit('/', 1)[-1])
            couleur = (prop.findtext('{http://apple.com/ns/ical/}calendar-color') or '').strip()
            out.append({'nom': nom[:120], 'url': url, 'composants': comps, 'ecriture': ecriture,
                        'couleur': couleur if re.fullmatch(r'#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?', couleur) else ''})
    out = [a for a in out if 'VEVENT' in a['composants']] or out
    if not out:
        raise Stop('caldav56123_caldav_absent')
    return sorted(out, key=lambda x: (not x['ecriture'], x['nom'].lower()))


# ------------------------------------------------------------------------------------------------ coffre
def _dossier(desk, ident):
    return Path(desk.c['state_dir']) / 'vault' / 'caldav56123' / re.sub(r'[^A-Za-z0-9_-]', '', ident)


def _ranger(desk, ident, valeur):
    from .vault567 import write
    return write(_dossier(desk, ident) / 'motdepasse.secret', valeur)


def _lire(desk, ident):
    from .common import read_secret
    chemin = _dossier(desk, ident) / 'motdepasse.secret'
    return read_secret(str(chemin)) if chemin.is_file() else ''


def _retirer(desk, ident):
    (_dossier(desk, ident) / 'motdepasse.secret').unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------------ comptes
def _identifiant(valeur):
    v = str(valeur or '').strip()
    if not 1 <= len(v) <= 200 or any(ord(c) < 32 for c in v):
        raise Stop('caldav56123_identifiant_invalide')
    return v


def _mot_de_passe(valeur):
    v = str(valeur or '')
    if not v or len(v) > 500 or any(c in v for c in '\r\n\x00'):
        raise Stop('caldav56123_mot_de_passe_requis')
    return v


def connecter(desk, owner, fournisseur, adresse, identifiant, mot_de_passe):
    """Découvre les agendas puis enregistre le compte (mot de passe au coffre) ; un compte déjà relié (même serveur, même identifiant)
    est mis à jour. Rien n'est enregistré si la découverte échoue."""
    ensure_schema(desk)
    fournisseur = str(fournisseur or 'autre')
    base = adresse_de(fournisseur, adresse)
    nom, mdp = _identifiant(identifiant), _mot_de_passe(mot_de_passe)
    agendas = decouvrir(desk, base, (nom, mdp))
    row = desk.db.execute("SELECT id FROM caldav56123_comptes WHERE owner=? AND base=? AND utilisateur=? AND etat='actif'",
                          (str(owner), base, nom)).fetchone()
    ident = row['id'] if row else secrets.token_hex(12)
    _ranger(desk, ident, mdp)
    if row:
        desk.db.execute('UPDATE caldav56123_comptes SET agendas=?, fournisseur=?, maj=? WHERE id=?',
                        (json.dumps(agendas, ensure_ascii=False), fournisseur, _iso(), ident))
    else:
        desk.db.execute('INSERT INTO caldav56123_comptes(id, owner, fournisseur, base, utilisateur, agendas, cibles, etat, cree, maj) '
                        "VALUES(?,?,?,?,?,?,'[]','actif',?,?)", (ident, str(owner), fournisseur, base, nom,
                                                                 json.dumps(agendas, ensure_ascii=False), _iso(), _iso()))
    desk.db.commit()
    desk.audit('caldav56123_relie', {'owner': str(owner), 'fournisseur': fournisseur, 'agendas': len(agendas)})
    return vue_compte(desk, owner, ident)


def _compte(desk, owner, ident):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM caldav56123_comptes WHERE id=? AND owner=?', (str(ident or ''), str(owner))).fetchone()
    if not row:
        raise Stop('caldav56123_compte_absent')
    return dict(row)


def _cibles(desk, owner):
    from . import calendar568
    try:
        return calendar568.targets(desk, owner)
    except Exception:   # noqa: BLE001 — table absente : aucune cible
        return []


def vue_compte(desk, owner, ident):
    r = _compte(desk, owner, ident)
    cibles = set(json.loads(r['cibles'] or '[]'))
    actives = {t['config'].get('url') for t in _cibles(desk, owner) if t['id'] in cibles and t['enabled']}
    agendas = [{**a, 'choisi': a['url'] in actives} for a in json.loads(r['agendas'] or '[]')]
    return {'compte': {'id': r['id'], 'fournisseur': LIBELLES.get(r['fournisseur'], r['fournisseur']), 'serveur': r['base'],
                       'utilisateur': r['utilisateur'], 'etat': r['etat'], 'etat_libelle': ETATS.get(r['etat'], r['etat'])}, 'agendas': agendas}


def comptes(desk, owner):
    ensure_schema(desk)
    return [vue_compte(desk, owner, r['id']) for r in desk.db.execute(
        "SELECT id FROM caldav56123_comptes WHERE owner=? AND etat='actif' ORDER BY maj DESC", (str(owner),))]


def _actif(desk, owner, ident):
    r = _compte(desk, owner, ident)
    mdp = _lire(desk, r['id'])
    if r['etat'] != 'actif' or not mdp:
        raise Stop('caldav56123_compte_absent')
    return r, mdp


def rafraichir(desk, owner, ident):
    """Relit la liste des agendas (agenda créé ou partagé depuis)."""
    r, mdp = _actif(desk, owner, ident)
    agendas = decouvrir(desk, r['base'], (r['utilisateur'], mdp))
    desk.db.execute('UPDATE caldav56123_comptes SET agendas=?, maj=? WHERE id=?', (json.dumps(agendas, ensure_ascii=False), _iso(), r['id']))
    desk.db.commit()
    return vue_compte(desk, owner, r['id'])


def choisir(desk, owner, ident, urls):
    """Les agendas cochés deviennent des cibles « caldav » de la personne ; un agenda décoché est désactivé (jamais supprimé)."""
    from . import calendar568
    r, mdp = _actif(desk, owner, ident)
    if not isinstance(urls, list) or len(urls) > 50:
        raise Stop('caldav56123_agenda_inconnu')
    connus = {a['url']: a for a in json.loads(r['agendas'] or '[]')}
    voulues = [str(u) for u in urls]
    if any(u not in connus for u in voulues):
        raise Stop('caldav56123_agenda_inconnu')
    if not voulues:
        raise Stop('caldav56123_aucun_agenda')
    ids = set(json.loads(r['cibles'] or '[]'))
    deja = {t['config'].get('url'): t for t in _cibles(desk, owner) if t['provider'] == 'caldav' and t['id'] in ids}
    prefixe = LIBELLES.get(r['fournisseur'], 'CalDAV') if r['fournisseur'] != 'autre' else 'CalDAV'
    for url, a in connus.items():
        if url in voulues:
            data = {'label': ('%s · %s' % (prefixe, a['nom']))[:120], 'enabled': True}
            if url in deja:
                data['id'] = deja[url]['id']
            else:
                data.update(provider='caldav', url=url, base_url=_origine(url), username=r['utilisateur'], password=mdp)
            ids.add(calendar568.save_target(desk, data, owner)['id'])
        elif url in deja and deja[url]['enabled']:
            calendar568.save_target(desk, {'id': deja[url]['id'], 'enabled': False}, owner)
    desk.db.execute('UPDATE caldav56123_comptes SET cibles=?, maj=? WHERE id=?', (json.dumps(sorted(ids)), _iso(), r['id']))
    desk.db.commit()
    desk.audit('caldav56123_agendas', {'owner': str(owner), 'choisis': len(voulues)})
    return vue_compte(desk, owner, r['id'])


def deconnecter(desk, owner, ident):
    """Demande expresse : cibles désactivées (jamais supprimées), mot de passe retiré du coffre d'AxiorHub, compte « déconnecté »."""
    from . import calendar568
    r = _compte(desk, owner, ident)
    ids = set(json.loads(r['cibles'] or '[]'))
    for t in _cibles(desk, owner):
        if t['id'] in ids and t['enabled']:
            calendar568.save_target(desk, {'id': t['id'], 'enabled': False}, owner)
    _retirer(desk, r['id'])
    desk.db.execute("UPDATE caldav56123_comptes SET etat='deconnecte', maj=? WHERE id=?", (_iso(), r['id']))
    desk.db.commit()
    desk.audit('caldav56123_deconnecte', {'owner': str(owner)})
    return {'etat': 'deconnecte', 'message': 'Compte déconnecté : ses agendas sont désactivés dans AxiorHub. Si vous n’utilisez plus ce mot de '
                                             'passe d’application, retirez-le aussi chez votre fournisseur.'}

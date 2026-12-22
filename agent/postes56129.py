"""5.6.129 (lot PO) : postes reliés en avant, liaison simplifiée.

Parcours présenté à l'avocat : **un poste seul** (version complète, pour le travail du cabinet), puis **des postes reliés** (réseau local
ou réseau privé Tailscale, sans serveur), puis **un serveur, facultatif**. Ce module n'ajoute ni transport, ni découverte, ni
cryptographie : il enchaîne en un geste les mécanismes existants.

- **PO1 — relier un poste en un geste.** Sur le poste autorité, « Inviter un poste » crée l'espace partagé s'il n'existe pas
  (``sync56108.creer_espace``) puis affiche le code d'appairage existant (``liaison56103.nouveau_code`` : 8 chiffres, usage unique,
  essais limités côté autorité), ici avec une durée courte (5 minutes par défaut, 10 au plus). La forme complète de l'invitation
  (code, adresse et port d'écoute, début de l'identifiant du poste autorité) est aussi montrée en QR code quand la bibliothèque déjà
  fournie avec AxiorHub est présente (``appareils5674.qr_svg``, segno embarqué). Sur l'autre poste, « Rejoindre avec un code » ouvre la
  fenêtre « Rejoindre le cabinet » (``sync56108.ouvrir_rejoindre``) puis appelle la fonction d'appairage existante
  (``liaison56103.appairer`` : SPAKE2, identités signées) ; elle n'est jamais réimplémentée. Côté poste qui rejoint, les échecs de code
  sont comptés en plus (5 en 10 minutes au plus). L'identifiant du poste joint doit commencer comme celui de l'invitation, sinon
  l'appairage est défait.
- **Empreinte courte lue à voix haute** : quatre mots (et six chiffres, identiques quelle que soit la langue de l'écran) dérivés des
  deux identifiants de liaison (empreintes des clés Ed25519 déjà utilisées par ``liaison56103``). Les deux postes affichent les mêmes
  mots ; l'administrateur du poste autorité n'accepte la demande d'adhésion (``sync56108.accepter_adhesion``) qu'après les avoir lus ;
  un refus, d'un côté ou de l'autre, défait l'appairage (``liaison56103.retirer``).
- **Découverte** : celle de la liaison (annonce UDP limitée au lien, sources privées seulement) ; ce module la rend **désactivable**
  (réglage ``postes56129:decouverte``) et ne liste les postes découverts que si elle est active. Jamais d'annonce vers Internet.
- **PO2 — Tailscale guidé** : détection par ``tailscale status --json`` (programme repéré et contrôlé par ``acces_distance56122``),
  adresses du réseau privé proposées (celle du poste autorité dans l'invitation, puis les postes en ligne du réseau), admission des
  adresses du VPN par l'administrateur (réglage existant ``liaison56103:vpn``), vérification de la connexion avec une explication en
  clair (pare-feu, règles d'accès du réseau privé). Aucune commande qui publie sur Internet n'est jamais lancée ; aucun port n'est
  ouvert par ce module (il ne fait que se connecter, vers une adresse privée ou du réseau privé seulement).

Les essais remplacent ``ADRESSES_LOCALES`` (adresses de ce poste) et ``acces_distance56122.EXECUTER`` (programme ``tailscale`` simulé) ;
la boucle locale (``boucle=True``) n'est jamais admise depuis l'interface.
"""
from datetime import datetime, timezone
import hashlib
from html import escape as e
import importlib
import ipaddress
import json
import re
import socket
import time
from urllib.parse import parse_qs, urlencode

from .common import Stop
from . import liaison56103 as L
from . import sync56108 as S

PREFIXE = 'm56129/postes/'
REGLAGE_DECOUVERTE = 'postes56129:decouverte'
REGLAGE_VERIFICATIONS = 'postes56129:verifications'
REGLAGE_ECHECS = 'postes56129:echecs'
REGLAGE_INVITATION = 'postes56129:invitation'   # adresse Tailscale annoncée et échéance (jamais le code)
DUREE_INVITATION = 300
DUREE_MIN, DUREE_MAX = 60, 600
ECHECS_MAX, ECHECS_FENETRE = 5, 600
MAX_VERIFICATIONS = 50
MAX_INVITATION = 400
SCHEMA_INVITATION = 'axiorhub-poste:1'
ETIQUETTE = b'axiorhub-postes-56129 verification v1'
ID_RE = re.compile(r'^[0-9a-f]{32}$')
DEBUT_ID_RE = re.compile(r'^[0-9a-f]{16}$')
ROLES_ADHESION = ('administrateur', 'avocat', 'assistant')

ADRESSES_LOCALES = None   # remplaçable dans les essais : ADRESSES_LOCALES() -> [adresses privées de ce poste]

# Quatre mots tirés de cette liste (6 bits chacun) : mots courants, sans accent, faciles à dire et à distinguer à l'oral. Ils restent en
# français sur tous les postes (deux postes réglés dans deux langues lisent les mêmes mots) ; les six chiffres servent aussi bien.
MOTS = ('abricot', 'ancre', 'arbre', 'avion', 'balcon', 'banane', 'bateau', 'bougie', 'boussole', 'cactus', 'camion', 'canard', 'carotte',
        'castor', 'cerise', 'chameau', 'citron', 'colibri', 'corail', 'crayon', 'dauphin', 'domino', 'dragon', 'flocon', 'fontaine', 'fourmi',
        'framboise', 'girafe', 'gland', 'guitare', 'hibou', 'horloge', 'igloo', 'jardin', 'kiwi', 'lapin', 'lavande', 'loutre', 'marmotte',
        'marteau', 'mouton', 'nuage', 'olive', 'orange', 'panda', 'papillon', 'parapluie', 'perroquet', 'piano', 'pinceau', 'poisson', 'pomme',
        'radis', 'renard', 'requin', 'robinet', 'sardine', 'soleil', 'tambour', 'tigre', 'tortue', 'tulipe', 'violon', 'volcan')
assert len(MOTS) == 64 and len(set(MOTS)) == 64

PARE_FEU = ('Le pare-feu de l’autre poste bloque probablement la liaison (port TCP %d). Sous Windows, quand AxiorHub demande l’accès au '
            'réseau, choisissez « Réseaux privés » seulement ; sous macOS, autorisez AxiorHub dans Réglages Système › Réseau › Pare-feu ; sous '
            'Ubuntu, si le pare-feu est actif, l’administrateur autorise ce port pour le réseau local ou le réseau privé Tailscale seulement. '
            'Avec Tailscale, vérifiez aussi que les règles d’accès de votre réseau privé permettent à ce poste de joindre l’autre. N’ouvrez '
            'aucun port sur la box Internet du cabinet : ce n’est jamais nécessaire.')


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _table(db, nom):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone() is not None


def _mon_id(desk, creer=False):
    try:
        return L.identite(desk.c['state_dir'], creer=creer).id
    except Stop:
        return ''


# ================================================================================================ empreinte courte
def mots_verification(id_a, id_b):
    """Mots et chiffres à lire à voix haute : identiques sur les deux postes (ordre des identifiants indifférent)."""
    a, b = str(id_a or ''), str(id_b or '')
    if not (ID_RE.fullmatch(a) and ID_RE.fullmatch(b)) or a == b:
        raise Stop('poste_absent')
    h = hashlib.sha256()
    for part in [ETIQUETTE] + sorted([a.encode('ascii'), b.encode('ascii')]):
        h.update(len(part).to_bytes(4, 'big') + part)
    d = h.digest()
    bits = int.from_bytes(d[:3], 'big')
    mots = [MOTS[(bits >> (18 - 6 * i)) & 63] for i in range(4)]
    n = int.from_bytes(d[3:7], 'big') % 10 ** 6
    return {'mots': mots, 'chiffres': '%03d %03d' % (n // 1000, n % 1000)}


def verification(desk, poste):
    return mots_verification(_mon_id(desk), poste)


def _verifications(desk):
    v = desk.settings(REGLAGE_VERIFICATIONS, {})
    return v if isinstance(v, dict) else {}


def _noter_verification(desk, poste, **champs):
    tout = _verifications(desk)
    ligne = dict(tout.get(poste) or {}, **champs, le=_maintenant())
    tout[poste] = ligne
    if len(tout) > MAX_VERIFICATIONS:   # les décisions les plus anciennes s'effacent d'abord ; une vérification en attente reste
        decides = sorted((k for k, x in tout.items() if x.get('etat') != 'a_verifier'), key=lambda k: tout[k].get('le', ''))
        for k in decides[:len(tout) - MAX_VERIFICATIONS]:
            del tout[k]
    desk.setting(REGLAGE_VERIFICATIONS, tout)
    return ligne


def invitation_permise(desk, poste):
    """Pour ``sync56108.accepter_invitation`` (intégration) : un poste qui rejoint n'accepte l'invitation d'un poste qu'il vient
    d'appairer qu'après avoir confirmé les mots (ou si aucune vérification n'est en cours pour lui : appairage antérieur au lot PO)."""
    v = _verifications(desk).get(str(poste or ''))
    return not (v and v.get('sens') == 'rejoint' and v.get('etat') in ('a_verifier', 'refuse'))


# ================================================================================================ découverte (celle de la liaison)
def decouverte_active(desk):
    """Pour ``liaison56103.service`` (intégration : ``decouverte=decouverte_active(desk)``) et pour la liste des postes proches."""
    try:
        return desk.settings(REGLAGE_DECOUVERTE, True) is not False
    except Exception:   # noqa: BLE001 — réglage illisible : prudence, pas d'annonce
        return False


def regler_decouverte(desk, par, actif):
    desk.setting(REGLAGE_DECOUVERTE, bool(actif))
    desk.audit('postes56129_decouverte', {'actif': bool(actif), 'par': str(par)[:80]})
    return {'actif': bool(actif), 'message': ('Découverte des postes du réseau local activée (réseau local seulement, jamais Internet).' if actif else
                                              'Découverte désactivée : saisissez l’adresse de l’autre poste, ou utilisez le QR code.')}


def postes_proches(desk):
    """Postes AxiorHub annoncés sur le réseau local ces 10 dernières minutes (lecture seule ; vide si la découverte est désactivée)."""
    if not decouverte_active(desk) or not _table(desk.db, 'liaison56103_decouverts') or not _table(desk.db, 'liaison56103_postes'):
        return []
    return [{'id': d['id'], 'nom': d['nom'], 'adresse': d['adresse'], 'port': d['port'], 'appaire': bool(d['appaire']),
             'empreinte': L.empreinte_lisible(d['id'])[:19]} for d in L.decouverts(desk)]


# ================================================================================================ Tailscale (PO2)
def _reseau_prive(adresse):
    from .acces_distance56122 import PLAGES_RESEAU
    try:
        a = ipaddress.ip_address(str(adresse))
    except ValueError:
        return False
    return any(a.version == p.version and a in p for p in PLAGES_RESEAU)


def etat_tailscale(delai=8):
    """Client Tailscale de ce poste (lecture seule) : installé, connecté, adresses de ce poste et postes du réseau privé. Seule la commande
    ``tailscale status --json`` est lancée ; un programme Windows sans signature valide « Tailscale Inc. » n'est pas utilisé."""
    from . import acces_distance56122 as AD
    out = {'installe': False, 'signature': None, 'connecte': False, 'etat': '', 'adresses': [], 'nom': '', 'pairs': []}
    chemin = AD.binaire()
    if not chemin:
        return out
    out['installe'] = True
    out['signature'] = AD.signature_ok(chemin)
    if out['signature'] is False:
        out['etat'] = 'signature_refusee'
        return out
    code, sortie, _ = AD._executer([chemin, 'status', '--json'], delai)
    try:
        data = json.loads(sortie) if sortie.strip().startswith('{') else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    out['etat'] = str(data.get('BackendState') or ('' if code == 0 else 'injoignable'))[:40]
    out['connecte'] = out['etat'] == 'Running'
    moi = data.get('Self') if isinstance(data.get('Self'), dict) else {}
    out['adresses'] = [str(a) for a in (moi.get('TailscaleIPs') or [])[:4] if _reseau_prive(a)]
    out['nom'] = L.nettoyer_nom(moi.get('HostName') or '', '')
    pairs = data.get('Peer') if isinstance(data.get('Peer'), dict) else {}
    for p in list(pairs.values())[:64]:
        if not isinstance(p, dict):
            continue
        ips = [str(a) for a in (p.get('TailscaleIPs') or [])[:4] if _reseau_prive(a)]
        if ips:
            nom = L.nettoyer_nom(p.get('HostName') or str(p.get('DNSName') or '').split('.')[0], 'Appareil')
            out['pairs'].append({'nom': nom, 'adresses': ips, 'en_ligne': p.get('Online') is True, 'systeme': str(p.get('OS') or '')[:20]})
    out['pairs'].sort(key=lambda p: (not p['en_ligne'], p['nom'].lower()))
    return out


def _ipv4(adresses):
    return next((a for a in adresses if ':' not in a), adresses[0] if adresses else '')


def regler_vpn(desk, par, actif):
    """Admettre (ou non) les adresses du réseau privé Tailscale dans la liaison : réglage existant ``liaison56103:vpn``."""
    desk.setting(L.REGLAGE_VPN, bool(actif))
    L.rafraichir_vpn(desk)
    desk.audit('postes56129_vpn', {'actif': bool(actif), 'par': str(par)[:80]})
    return {'actif': bool(actif), 'message': ('Adresses du réseau privé Tailscale admises pour relier les postes (toujours entre postes appairés, '
                                              'sessions chiffrées).' if actif else 'Réseau local seulement : les adresses Tailscale sont refusées.')}


def regler_ecoute_tailscale(desk, par, etat=None):
    """Poste autorité joint par Tailscale : la liaison écoute sur l'adresse Tailscale de ce poste (réglage existant ``liaison56103:adresse``).
    Elle n'écoute que sur une adresse : les postes du réseau local la joignent alors aussi par Tailscale."""
    etat = etat or etat_tailscale()
    if not etat['connecte'] or not etat['adresses']:
        raise Stop('tailscale_non_connecte')
    L.rafraichir_vpn(desk)
    if not L._VPN['actif']:
        raise Stop('vpn_non_admis')
    adresse = _ipv4(etat['adresses'])
    desk.setting(L.REGLAGE_ADRESSE, adresse)
    desk.audit('postes56129_ecoute_tailscale', {'par': str(par)[:80]})
    return {'adresse': adresse, 'message': 'La liaison de ce poste écoutera sur son adresse Tailscale (%s) au prochain passage.' % adresse}


# ================================================================================================ adresses
def _adresses_locales():
    if ADRESSES_LOCALES is not None:
        return list(ADRESSES_LOCALES())
    return L.adresses_locales()


def adresses_invitation(desk, tailscale=None):
    """Adresse(s) où ce poste écoute (ou écoutera) : celle du service de liaison s'il tourne, sinon ses adresses privées ; plus son
    adresse Tailscale si les adresses du VPN sont admises."""
    L.rafraichir_vpn(desk)
    service = desk.settings(L.REGLAGE_SERVICE, {}) or {}
    port = L.port_ecoute(desk)
    locales = []
    if isinstance(service, dict) and service.get('etat') == 'a_l_ecoute' and service.get('adresse'):
        locales.append(str(service['adresse']))
        try:
            port = L.verifier_port(service.get('port'))
        except Stop:
            pass
    voulue = str(desk.settings(L.REGLAGE_ADRESSE, '') or '')
    for a in ([voulue] if voulue else []) + _adresses_locales():
        if a and a not in locales:
            locales.append(a)
    propres = []
    for a in locales:
        try:
            propres.append(L.verifier_adresse(a))
        except Stop:
            continue
    ts = ''
    if L._VPN['actif']:
        etat = tailscale if tailscale is not None else etat_tailscale()
        if etat.get('connecte') and etat.get('adresses'):
            ts = _ipv4(etat['adresses'])
    lan = [a for a in propres if a != ts]
    return {'adresse': lan[0] if lan else (ts or ''), 'autres': lan[1:4], 'tailscale': ts, 'port': port}


# ================================================================================================ invitation (PO1)
def texte_invitation(code, ident, adresse='', port=0, tailscale=''):
    champs = [('c', L.normaliser_code(code)), ('i', str(ident)[:16])]
    if adresse:
        champs.append(('a', adresse))
    if tailscale:
        champs.append(('t', tailscale))
    if port:
        champs.append(('p', str(int(port))))
    return SCHEMA_INVITATION + '?' + urlencode(champs)


def lire_invitation(texte):
    """Code seul (« 1234-5678 ») ou forme complète (lien ``axiorhub-poste:1?…`` du QR code). Contrôle de forme seulement ; les adresses
    sont vérifiées (plages privées) au moment de se connecter."""
    brut = str(texte or '').strip()
    if not brut or len(brut) > MAX_INVITATION:
        raise Stop('invitation_illisible')
    if re.fullmatch(r'[0-9\s\-.]{8,12}', brut):
        return {'code': L.normaliser_code(brut)}
    if not brut.startswith(SCHEMA_INVITATION + '?'):
        raise Stop('invitation_illisible')
    q = parse_qs(brut[len(SCHEMA_INVITATION) + 1:], keep_blank_values=False, max_num_fields=8)
    un = {k: v[0] for k, v in q.items() if len(v) == 1}
    if set(q) - {'c', 'i', 'a', 't', 'p'} or len(un) != len(q) or 'c' not in un:
        raise Stop('invitation_illisible')
    out = {'code': L.normaliser_code(un['c'])}
    if 'i' in un:
        if not DEBUT_ID_RE.fullmatch(un['i']):
            raise Stop('invitation_illisible')
        out['i'] = un['i']
    for cle in ('a', 't'):
        if cle in un:
            try:
                out[cle] = str(ipaddress.ip_address(un[cle].strip('[]')))
            except ValueError:
                raise Stop('invitation_illisible') from None
    if 'p' in un:
        out['p'] = L.verifier_port(un['p'])
    return out


def inviter(desk, par, personne_nom='', nom_cabinet='', compte='cabinet', duree=DUREE_INVITATION):
    """Poste autorité : un geste. Crée l'espace partagé s'il n'existe pas encore, puis affiche un code d'appairage court (usage unique)."""
    if S.desactivee(desk):
        raise Stop('synchronisation_desactivee')
    S.ensure_schema(desk)
    ident = L.identite(desk.c['state_dir'])
    esp = S.espace_cabinet(desk)
    cree = False
    if esp is None:
        if S.rejoindre_en_cours(desk):
            raise Stop('rejoindre_en_cours')
        S.creer_espace(desk, nom_cabinet or 'Cabinet', personne_nom, compte, par)
        cree = True
    elif esp['autorite'] != ident.id:
        raise Stop('autorite_requise')
    try:
        duree = int(duree)
    except (TypeError, ValueError):
        duree = DUREE_INVITATION
    duree = max(DUREE_MIN, min(DUREE_MAX, duree))
    code = L.nouveau_code(desk, duree)
    adr = adresses_invitation(desk)
    texte = texte_invitation(code['code'], ident.id, adr['adresse'], adr['port'], adr['tailscale'])
    desk.setting(REGLAGE_INVITATION, {'tailscale': adr['tailscale'], 'expire': code['expire']})
    desk.audit('postes56129_invitation', {'par': str(par)[:80], 'minutes': duree // 60, 'espace_cree': cree})   # jamais le code
    return {'code': code['code'], 'expire': code['expire'], 'minutes': duree // 60, 'adresse': adr['adresse'], 'tailscale': adr['tailscale'],
            'port': adr['port'], 'poste': L.empreinte_lisible(ident.id)[:19], 'invitation': texte, 'espace_cree': cree,
            'message': ('Code %s valable %d minutes, une seule fois : saisissez-le sur l’autre poste (« Rejoindre avec un code »).'
                        % (code['code'], duree // 60))}


def invitation_active(desk):
    """Invitation en cours sur ce poste autorité (lecture seule) ou None."""
    actif = L.code_actif(desk.c['state_dir'])
    ident = _mon_id(desk)
    if not actif or not ident:
        return None
    note = desk.settings(REGLAGE_INVITATION, {}) or {}
    ts = str(note.get('tailscale') or '') if isinstance(note, dict) and float(note.get('expire') or 0) >= float(actif['expire']) - 1 else ''
    adr = adresses_invitation(desk, tailscale={'connecte': bool(ts), 'adresses': [ts] if ts else []})
    code = actif['code']
    return {'code': code[:4] + '-' + code[4:], 'essais': int(actif['essais']), 'expire': float(actif['expire']),
            'minutes': max(1, int((float(actif['expire']) - time.time() + 59) // 60)), 'adresse': adr['adresse'], 'port': adr['port'],
            'invitation': texte_invitation(code, ident, adr['adresse'], adr['port'], adr['tailscale']), 'poste': L.empreinte_lisible(ident)[:19]}


def qr_invitation(desk):
    """QR code (SVG) de la forme complète de l'invitation en cours ; recalculé à chaque appel, jamais gardé."""
    inv = invitation_active(desk)
    if not inv:
        raise Stop('invitation_expiree')
    try:
        from .appareils5674 import qr_svg
        return qr_svg(inv['invitation'])
    except ImportError:
        raise Stop('qr_indisponible') from None


# ================================================================================================ rejoindre (PO1)
def _echecs(desk):
    v = desk.settings(REGLAGE_ECHECS, [])
    limite = time.time() - ECHECS_FENETRE
    return [t for t in (v if isinstance(v, list) else []) if isinstance(t, (int, float)) and t > limite]


def _noter_echec(desk):
    desk.setting(REGLAGE_ECHECS, (_echecs(desk) + [time.time()])[-ECHECS_MAX:])


def adresses_proposees(desk, invitation=None, tailscale=None):
    """Adresses candidates pour joindre le poste autorité : celles de l'invitation, les postes découverts sur le réseau local, puis les
    appareils en ligne du réseau privé Tailscale (si ce poste y est connecté)."""
    out, vues = [], set()

    def ajouter(adresse, port, source, nom=''):
        if adresse and adresse not in vues:
            vues.add(adresse)
            out.append({'adresse': adresse, 'port': int(port or L.PORT_TCP), 'source': source, 'nom': nom})
    inv = invitation or {}
    for cle in ('a', 't'):
        ajouter(inv.get(cle), inv.get('p'), 'invitation')
    for d in postes_proches(desk):
        if not d['appaire'] and (not inv.get('i') or d['id'].startswith(inv['i'])):
            ajouter(d['adresse'], d['port'], 'reseau_local', d['nom'])
    etat = tailscale if tailscale is not None else etat_tailscale()
    if etat.get('connecte'):
        for p in etat.get('pairs') or []:
            if p['en_ligne']:
                ajouter(_ipv4(p['adresses']), inv.get('p'), 'tailscale', p['nom'])
    return out


def rejoindre(desk, par, invitation, personne_nom, adresse='', port='', compte='cabinet', boucle=False, tailscale=None):
    """Poste qui rejoint : un geste. Fenêtre « Rejoindre le cabinet », puis appairage par la fonction existante de la liaison ; rend les mots
    à lire à voix haute. ``boucle`` : essais seulement (127.0.0.1), jamais depuis l'interface."""
    if len(_echecs(desk)) >= ECHECS_MAX:
        raise Stop('trop_d_essais')
    inv = lire_invitation(invitation)
    if S.desactivee(desk):
        raise Stop('synchronisation_desactivee')
    S.ensure_schema(desk)
    if S.espace_cabinet(desk) is not None:
        raise Stop('espace_deja_present')
    adresse = str(adresse or '').strip()
    L.rafraichir_vpn(desk)
    if adresse:
        cibles = [(adresse, port or inv.get('p') or L.PORT_TCP)]
    else:
        candidates = adresses_proposees(desk, inv, tailscale if tailscale is not None else {'connecte': False})
        de_l_invitation = [c for c in candidates if c['source'] == 'invitation']
        if de_l_invitation:   # adresse du réseau local d'abord, puis l'adresse Tailscale de l'invitation si la première ne répond pas
            cibles = [(c['adresse'], port or c['port']) for c in de_l_invitation]
        elif len(candidates) == 1:
            cibles = [(candidates[0]['adresse'], port or candidates[0]['port'])]
        else:
            raise Stop('adresse_a_choisir')
    admises = []
    for i, (a, pt) in enumerate(cibles):
        try:
            admises.append((L.verifier_adresse(a, boucle), L.verifier_port(pt)))
        except Stop:
            if i == len(cibles) - 1 and not admises:
                raise
    if not S.rejoindre_en_cours(desk):
        S.ouvrir_rejoindre(desk, personne_nom, compte, '', par)
    for i, (adresse, port) in enumerate(admises):
        try:
            res = L.appairer(desk, adresse, port, inv['code'], boucle=boucle)
            break
        except Stop as ex:
            code = str(ex).split(':')[0]
            if code in ('code_refuse', 'aucun_code_actif'):
                _noter_echec(desk)
            if code != 'poste_injoignable' or i == len(admises) - 1:
                raise
    if inv.get('i') and not res['id'].startswith(inv['i']):
        L.retirer(desk, res['id'], par)
        _noter_echec(desk)
        raise Stop('poste_inattendu')
    r = S.rejoindre_en_cours(desk)
    if r is not None:   # seul ce poste autorité peut désormais inviter ce poste dans son cabinet
        desk.setting(S.REGLAGE_REJOINDRE, dict(r, poste=res['id']))
    _noter_verification(desk, res['id'], sens='rejoint', nom=res['nom'], etat='a_verifier')
    v = verification(desk, res['id'])
    desk.audit('postes56129_rejoindre', {'poste': res['id'], 'par': str(par)[:80]})
    return {'poste': res['id'], 'nom': res['nom'], **v,
            'message': ('Poste « %s » relié. Lisez à voix haute avec la personne de l’autre poste : %s (%s). Les mêmes mots doivent y '
                        'être affichés.' % (res['nom'], ' · '.join(v['mots']), v['chiffres']))}


# ================================================================================================ vérification des deux côtés
def demandes(desk):
    """Poste autorité : demandes d'adhésion en attente, avec les mots à lire (lecture seule)."""
    esp = S.espace_cabinet(desk) if _table(desk.db, 'sync56108_espaces') else None
    moi = _mon_id(desk)
    if esp is None or esp['autorite'] != moi or not _table(desk.db, 'sync56108_adhesions'):
        return []
    out = []
    for a in desk.db.execute("SELECT * FROM sync56108_adhesions WHERE etat='en_attente' AND espace=? ORDER BY recu_le", (esp['id'],)):
        try:
            v = mots_verification(moi, a['poste'])
        except Stop:
            continue
        out.append({'poste': a['poste'], 'nom_poste': a['nom_poste'], 'personne': a['personne_nom'], **v})
    return out


def a_confirmer(desk):
    """Poste qui rejoint : appairages dont les mots restent à confirmer (lecture seule)."""
    moi = _mon_id(desk)
    out = []
    for poste, v in _verifications(desk).items():
        if v.get('sens') == 'rejoint' and v.get('etat') == 'a_verifier' and moi:
            try:
                out.append({'poste': poste, 'nom': v.get('nom') or 'Poste', **mots_verification(moi, poste)})
            except Stop:
                continue
    return out


def confirmer(desk, par, poste, accord, role=None):
    """Mots lus à voix haute : identiques (``accord``) ou non. Poste autorité : accepte ou refuse la demande d'adhésion. Poste qui
    rejoint : confirme, ou défait l'appairage. Un refus retire toujours le poste appairé."""
    poste = str(poste or '')
    if not ID_RE.fullmatch(poste):
        raise Stop('introuvable')
    moi = _mon_id(desk)
    esp = S.espace_cabinet(desk) if _table(desk.db, 'sync56108_espaces') else None
    if esp is not None and esp['autorite'] == moi:
        a = desk.db.execute("SELECT * FROM sync56108_adhesions WHERE poste=? AND etat='en_attente'", (poste,)).fetchone() \
            if _table(desk.db, 'sync56108_adhesions') else None
        if accord:
            if not a:
                raise Stop('demande_pas_encore_recue')
            out = S.accepter_adhesion(desk, poste, par, role=role if role in ROLES_ADHESION else None)
        else:
            if a:
                S.accepter_adhesion(desk, poste, par, refuser=True)
            try:
                L.retirer(desk, poste, par)
            except Stop:
                pass
            out = {'etat': 'refusee'}
        _noter_verification(desk, poste, sens='invite', nom=(a['nom_poste'] if a else ''), etat='confirme' if accord else 'refuse')
        message = ('Poste accepté : il reçoit l’espace partagé au prochain échange.' if accord else
                   'Demande refusée et appairage défait : rien n’est partagé avec ce poste.')
    else:
        v = _verifications(desk).get(poste)
        if not v or v.get('sens') != 'rejoint':
            raise Stop('introuvable')
        if accord:
            out = {'etat': 'confirme'}
            message = 'Mots confirmés : l’administrateur de l’autre poste accepte maintenant ce poste.'
        else:
            try:
                L.retirer(desk, poste, par)
            except Stop:
                pass
            r = S.rejoindre_en_cours(desk)
            if r is not None and r.get('poste') == poste:
                desk.db.execute('DELETE FROM settings WHERE key=?', (S.REGLAGE_REJOINDRE,))
                desk.db.commit()
            out = {'etat': 'refuse'}
            message = 'Mots différents : appairage défait. Recommencez avec un nouveau code, en vérifiant l’adresse de l’autre poste.'
        _noter_verification(desk, poste, etat='confirme' if accord else 'refuse')
    desk.audit('postes56129_verification', {'poste': poste, 'accord': bool(accord), 'par': str(par)[:80]})
    return dict(out, message=message)


# ================================================================================================ vérifier la connexion (PO2)
def verifier_connexion(desk, adresse, port=None, boucle=False, delai=4):
    """Connexion TCP vers la liaison de l'autre poste (adresse privée ou du réseau privé seulement), puis fermée sans rien envoyer.
    Rend un état et une explication en clair."""
    L.rafraichir_vpn(desk)
    adresse = L.verifier_adresse(adresse, boucle)
    port = L.verifier_port(port or L.PORT_TCP)
    try:
        sock = socket.create_connection((adresse, port), timeout=delai)
    except ConnectionRefusedError:
        return {'etat': 'refuse', 'adresse': adresse, 'port': port,
                'message': ('L’autre poste répond, mais rien n’écoute sur le port %d : sur lui, cliquez sur « Inviter un poste » (la liaison '
                            's’y met à l’écoute pendant la validité du code) et vérifiez que le port est le même.' % port)}
    except socket.timeout:
        return {'etat': 'sans_reponse', 'adresse': adresse, 'port': port, 'message': 'Aucune réponse. ' + PARE_FEU % port}
    except OSError:
        return {'etat': 'injoignable', 'adresse': adresse, 'port': port,
                'message': ('Aucun chemin vers cette adresse : les deux postes sont-ils sur le même réseau local, ou connectés tous deux au même '
                            'réseau privé Tailscale ? Vérifiez l’adresse affichée sur l’autre poste.')}
    try:
        sock.close()
    except OSError:
        pass
    return {'etat': 'joignable', 'adresse': adresse, 'port': port,
            'message': 'L’autre poste répond sur le port %d : saisissez le code qu’il affiche.' % port}


# ================================================================================================ parcours
def parcours(desk):
    """Étape du parcours : 'seul' (poste seul), 'en_cours' (rejoindre ou invitation en cours), 'relie' (postes reliés)."""
    if not _table(desk.db, 'sync56108_espaces'):
        return {'etape': 'seul', 'postes': 0}
    esp = S.espace_cabinet(desk)
    if esp is None:
        return {'etape': 'en_cours' if S.rejoindre_en_cours(desk) else 'seul', 'postes': 0}
    moi = _mon_id(desk)
    autres = desk.db.execute('SELECT COUNT(*) FROM sync56108_membres WHERE espace=? AND retire=0 AND poste<>?', (esp['id'], moi)) \
        .fetchone()[0] if _table(desk.db, 'sync56108_membres') else 0
    return {'etape': 'relie' if autres else 'en_cours', 'postes': int(autres), 'autorite': esp['autorite'] == moi, 'espace': esp['nom']}


# ================================================================================================ Paramètres
PARCOURS = ('<ol class="po129-parcours"><li><strong>Un poste seul</strong> : la version poste est complète, pour le travail du cabinet ; '
            'vos données restent sur cet ordinateur.</li><li><strong>Des postes reliés</strong> : sur le réseau local du cabinet, ou par le '
            'réseau privé Tailscale en télétravail, sans serveur ; chaque poste garde sa base, seuls les dossiers choisis sont partagés.</li>'
            '<li><strong>Un serveur, facultatif</strong> : pour accéder depuis le navigateur de tous les ordinateurs ou utiliser Nextcloud, '
            'avec un prestataire qui le tient à jour.</li></ol>')


def _form(route, champs, bouton, classe='', confirm='', reload=True):
    return ('<form class="m5-form po129-form" data-api="%s%s"%s%s>%s<button class="ax-btn%s" type="submit">%s</button>'
            '<p role="status" class="m5-status"></p></form>') % (
        PREFIXE, e(route, quote=True), ' data-reload' if reload else '', (' data-confirm="%s"' % e(confirm, quote=True)) if confirm else '',
        champs, (' ' + classe) if classe else '', e(bouton))


def _cache(nom, valeur):
    return '<input type="hidden" name="%s" value="%s">' % (e(nom, quote=True), e(str(valeur), quote=True))


def _mots_html(v):
    return '<span class="po129-mots"><strong>%s</strong> <span class="ax-muted">(%s)</span></span>' % (e(' · '.join(v['mots'])), e(v['chiffres']))


def section_html(desk, prefix, role, auth=None):
    """Rubrique « Postes reliés » (Paramètres › Postes et sauvegarde). Aucune écriture pendant l'affichage."""
    if auth is not None and not (auth or {}).get('poste'):
        return ''
    admin = role == 'administrateur'
    p = parcours(desk)
    etat = {'seul': 'Ce poste travaille seul.', 'en_cours': 'Liaison en cours de mise en place.',
            'relie': 'Postes reliés : %d autre(s) poste(s) dans l’espace « %s ».' % (p.get('postes', 0), p.get('espace', ''))}[p['etape']]
    tete = ('<section class="ax-card po129" id="postes56129"><h2>Postes reliés</h2>%s<p class="po129-etat" role="status">%s</p>' % (
        PARCOURS, e(etat)))
    if not admin:
        return tete + '<p class="ax-muted">Seul un administrateur relie les postes du cabinet.</p></section>'
    corps = []
    esp = S.espace_cabinet(desk) if _table(desk.db, 'sync56108_espaces') else None
    moi = _mon_id(desk)
    autorite = esp is not None and esp['autorite'] == moi
    rejoint = S.rejoindre_en_cours(desk) if esp is None else None
    # 1. inviter (poste autorité, ou poste seul qui devient l'autorité)
    if autorite or (esp is None and not rejoint):
        champs = '' if esp is not None else (
            '<label>Nom du cabinet<input name="nom_cabinet" maxlength="120" placeholder="Cabinet"></label>'
            '<label>Votre nom (la personne, pas l’ordinateur)<input name="personne" maxlength="120" required></label>')
        inv = invitation_active(desk) if autorite else None
        bloc = ''
        if inv:
            qr = ('<img class="po129-qr" alt="QR code de l’invitation" width="200" height="200" src="%s/api440/%sqr?v=%d">' % (
                e(prefix, quote=True), PREFIXE, int(inv['expire']))) if _qr_disponible() else ''
            bloc = ('<div class="po129-invitation" role="status"><p>Code à saisir sur l’autre poste : <strong class="po129-code">%s</strong> '
                    '<span class="ax-muted">(valable encore %d min, %d essai(s), une seule fois)</span></p>%s<p class="ax-muted">Ou collez ce lien '
                    'dans « Rejoindre avec un code » :</p><p><code class="po129-lien">%s</code></p><p class="ax-muted">Identifiant de ce poste : '
                    '<code>%s</code></p></div>') % (e(inv['code']), inv['minutes'], inv['essais'], qr, e(inv['invitation']), e(inv['poste']))
        corps.append('<h3>Inviter un poste</h3><p>Sur ce poste, un clic affiche un code court ; sur l’autre poste, saisissez-le dans « Rejoindre '
                     'avec un code ».%s</p>' % ('' if esp is not None else ' L’espace partagé du cabinet est créé à cette occasion.')
                     + _form('inviter', champs, 'Inviter un poste') + bloc)
    # 2. demandes reçues (poste autorité) : mots à lire avant d'accepter
    if autorite:
        lignes = []
        for d in demandes(desk):
            cible = _cache('poste', d['poste'])
            lignes.append('<li><p><strong>%s</strong> — %s</p><p>Lisez à voix haute avec la personne de l’autre poste : %s</p>%s%s</li>' % (
                e(d['nom_poste'] or 'Poste'), e(d['personne']), _mots_html(d),
                _form('confirmer', cible + _cache('accord', 'oui') + '<label>Rôle<select name="role"><option value="avocat">avocat</option>'
                      '<option value="assistant">assistant</option><option value="administrateur">administrateur</option></select></label>',
                      'Les mots sont identiques : accepter'),
                _form('confirmer', cible + _cache('accord', 'non'), 'Mots différents : refuser', 'ghost',
                      'Refuser ce poste ? L’appairage sera défait.')))
        if lignes:
            corps.append('<h3>Postes qui demandent à rejoindre</h3><ul class="po129-demandes">%s</ul>' % ''.join(lignes))
    # 3. rejoindre (poste seul ou fenêtre « Rejoindre » ouverte)
    if esp is None:
        options = ''.join('<option value="%s|%d">%s — %s</option>' % (e(c['adresse'], quote=True), c['port'], e(c['nom'] or c['adresse']),
                                                                    e(c['adresse'])) for c in adresses_proposees(desk, tailscale={'connecte': False}))
        choix = ('<label>Poste trouvé sur le réseau local<select name="cible"><option value="">—</option>%s</select></label>' % options
                 if options else '')
        corps.append('<h3>Rejoindre avec un code</h3><p>Sur le poste qui a créé l’espace : « Inviter un poste ». Ici : le code (ou le lien) '
                     'qu’il affiche.</p>' + _form(
                         'rejoindre', '<label>Code ou lien d’invitation<input name="invitation" autocomplete="off" required maxlength="%d" '
                                      'placeholder="1234-5678"></label>' % MAX_INVITATION
                         + ('' if rejoint else '<label>Votre nom (la personne, pas l’ordinateur)<input name="personne" maxlength="120" '
                                               'required></label>')
                         + choix + '<details><summary>Adresse saisie à la main</summary><label>Adresse de l’autre poste<input name="adresse" '
                                   'maxlength="64"></label><label>Port<input name="port" inputmode="numeric" maxlength="5" placeholder="%d"></label>'
                                   '</details>' % L.PORT_TCP, 'Rejoindre'))
    for c in a_confirmer(desk):
        cible = _cache('poste', c['poste'])
        corps.append('<div class="po129-verifier" role="status"><h3>Vérifier le poste « %s »</h3><p>Lisez à voix haute avec la personne de '
                     'l’autre poste : %s</p>%s%s</div>' % (
                         e(c['nom']), _mots_html(c), _form('confirmer', cible + _cache('accord', 'oui'), 'Les mots sont identiques'),
                         _form('confirmer', cible + _cache('accord', 'non'), 'Mots différents', 'ghost', 'Défaire cet appairage ?')))
    # 4. découverte
    actif = decouverte_active(desk)
    corps.append('<h3>Découverte des postes</h3><p class="ax-muted">Chaque poste s’annonce sur le réseau local seulement (jamais sur '
                 'Internet), pendant qu’il attend un autre poste ou qu’il est relié.</p>' + _form(
                     'decouverte', _cache('actif', 'non' if actif else 'oui'),
                     'Désactiver la découverte' if actif else 'Activer la découverte', 'ghost'))
    # 5. Tailscale et vérification de la connexion
    vpn = desk.settings(L.REGLAGE_VPN, False) is True
    corps.append('<details class="po129-tailscale"><summary>Postes reliés par Tailscale (télétravail)</summary><p>Installez et connectez '
                 'Tailscale sur chaque poste (Paramètres › Accès à distance), avec le même compte ou le même serveur Headscale. Puis :</p>'
                 '<ol><li>admettez les adresses du réseau privé Tailscale ;</li><li>sur le poste qui invite, faites écouter la liaison sur son '
                 'adresse Tailscale ;</li><li>sur l’autre poste, vérifiez la connexion puis saisissez le code.</li></ol>'
                 + _form('vpn', _cache('actif', 'non' if vpn else 'oui'), 'Refuser les adresses Tailscale' if vpn else
                         'Admettre les adresses Tailscale', 'ghost')
                 + _form('ecoute', '', 'Écouter sur l’adresse Tailscale de ce poste', 'ghost')
                 + '<p class="ax-muted">Aucun port n’est ouvert sur Internet : les postes ne se joignent que par le réseau local ou le réseau '
                   'privé chiffré.</p></details>')
    corps.append('<h3>Vérifier la connexion</h3>' + _form(
        'verifier', '<label>Adresse de l’autre poste<input name="adresse" maxlength="64" required></label><label>Port<input name="port" '
                    'inputmode="numeric" maxlength="5" placeholder="%d"></label>' % L.PORT_TCP, 'Vérifier', 'ghost', reload=False))
    return tete + ''.join(corps) + '</section>'


def _qr_disponible():
    import importlib.util   # bibliothèque segno déjà fournie avec AxiorHub (``agent/_vendor``)
    try:
        return importlib.util.find_spec('._vendor.segno', __package__) is not None
    except (ImportError, ValueError):
        return False


# ================================================================================================ routes
ROUTES_POST = ('inviter', 'rejoindre', 'confirmer', 'decouverte', 'vpn', 'ecoute', 'verifier')
ROUTES_GET = ('etat', 'qr', 'tailscale')
MESSAGES = {
    'role_insuffisant': 'Réservé à l’administrateur de ce poste.', 'route_inconnue': 'Route inconnue.',
    'reserve_au_poste': 'Les postes reliés n’existent que sur les postes de travail.',
    'invitation_illisible': 'Code ou lien illisible : saisissez les 8 chiffres affichés sur l’autre poste (1234-5678), ou collez le lien entier.',
    'invitation_expiree': 'Aucune invitation en cours : cliquez sur « Inviter un poste ».',
    'qr_indisponible': 'QR code indisponible sur ce poste : saisissez le code.',
    'trop_d_essais': 'Trop de codes refusés : attendez dix minutes, puis demandez un nouveau code sur l’autre poste.',
    'poste_inattendu': 'Le poste joint n’est pas celui de l’invitation : appairage défait. Vérifiez l’adresse de l’autre poste.',
    'adresse_a_choisir': 'Choisissez le poste trouvé sur le réseau local, ou saisissez l’adresse de l’autre poste.',
    'rejoindre_en_cours': 'Ce poste attend déjà de rejoindre un cabinet : terminez ou laissez expirer cette demande.',
    'demande_pas_encore_recue': 'La demande de l’autre poste n’est pas encore arrivée : attendez quelques secondes puis rechargez la page.',
    'tailscale_non_connecte': 'Tailscale n’est pas connecté sur ce poste (Paramètres › Accès à distance).',
    'vpn_non_admis': 'Admettez d’abord les adresses du réseau privé Tailscale.',
    'poste_absent': 'Poste inconnu.'}


def _message(code):
    if code.startswith('adresse_non_privee'):
        texte = L.message_adresse(code)
        if _reseau_prive(code.partition(':')[2]):
            texte = ('Adresse du réseau privé Tailscale : admettez d’abord les adresses Tailscale (rubrique « Postes reliés par Tailscale »).')
        return texte
    if code in MESSAGES:
        return MESSAGES[code]
    for module in ('sync56108_web', 'liaison_web56103'):
        try:
            m = importlib.import_module('.' + module, __package__).MESSAGES
        except (ImportError, AttributeError):
            continue
        if code in m:
            return m[code]
    return 'Action impossible.'


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if role != 'administrateur':
        return False
    return (method == 'POST' and route in ROUTES_POST) or (method in ('GET', 'HEAD') and route in ROUTES_GET)


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _oui(valeur):
    return valeur is True or str(valeur).strip().lower() in ('oui', 'true', '1', 'on')


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = str(name).split('?', 1)[0][len(PREFIXE):]
    try:
        if env.get('axiorhub.distant'):   # jamais depuis un appareil relié à distance (téléphone)
            raise Stop('role_insuffisant')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant' if route in ROUTES_POST + ROUTES_GET else 'route_inconnue')
        if not (auth or {}).get('poste'):
            raise Stop('reserve_au_poste')
        if method in ('GET', 'HEAD'):
            if route == 'qr':
                return {'status': '200 OK', 'kind': 'image/svg+xml', 'body': qr_invitation(desk), 'headers': [('Cache-Control', 'no-store')]}
            if route == 'tailscale':
                t = etat_tailscale()
                return _out({'tailscale': t, 'adresses': adresses_proposees(desk, tailscale=t), 'vpn': desk.settings(L.REGLAGE_VPN, False) is True})
            return _out({'parcours': parcours(desk), 'demandes': demandes(desk), 'a_confirmer': a_confirmer(desk),
                         'proches': postes_proches(desk), 'decouverte': decouverte_active(desk),
                         'invitation': bool(L.code_actif(desk.c['state_dir']))})
        from .web440 import check_post
        d = check_post(env, auth)
        if route == 'inviter':
            out = inviter(desk, owner, str(d.get('personne') or ''), str(d.get('nom_cabinet') or ''), duree=d.get('duree') or DUREE_INVITATION)
        elif route == 'rejoindre':
            adresse, port = str(d.get('adresse') or '').strip(), str(d.get('port') or '').strip()
            if not adresse and d.get('cible'):
                adresse, _, port = str(d['cible']).rpartition('|')
            r = S.rejoindre_en_cours(desk)
            personne = str(d.get('personne') or '') or ((S.personne_locale(desk) or {}).get('nom', '') if r else '')
            out = rejoindre(desk, owner, d.get('invitation'), personne, adresse, port)
        elif route == 'confirmer':
            out = confirmer(desk, owner, d.get('poste'), _oui(d.get('accord')), d.get('role'))
        elif route == 'decouverte':
            out = regler_decouverte(desk, owner, _oui(d.get('actif')))
        elif route == 'vpn':
            out = regler_vpn(desk, owner, _oui(d.get('actif')))
        elif route == 'ecoute':
            out = regler_ecoute_tailscale(desk, owner)
        else:
            out = verifier_connexion(desk, d.get('adresse'), d.get('port') or None)
        return _out(out)
    except Stop as ex:
        code = str(ex).split(':')[0] if not str(ex).startswith('adresse_non_privee') else str(ex)
        base = code.split(':')[0]
        statut = ('403 Forbidden' if base in ('role_insuffisant', 'reserve_au_poste') else '404 Not Found' if base in ('route_inconnue', 'introuvable')
                  else '409 Conflict' if base in ('espace_deja_present', 'rejoindre_en_cours', 'autorite_requise') else '422 Unprocessable Entity')
        return _out({'error': base, 'message': _message(code)}, statut)

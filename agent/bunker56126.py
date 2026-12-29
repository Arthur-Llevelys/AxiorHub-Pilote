"""5.6.126 (lot BK) : mode « Bunker » — rien ne sort du cabinet : IA locale seulement, aucun connecteur, aucune recherche en ligne.

Interrupteur de l'ADMINISTRATEUR (fichier ``bunker56126.json`` du dossier d'état, lu sans base : il vaut dès le démarrage de chaque
processus). Mode actif :

- **Passerelle** (``common.HTTP`` via ``passerelle5689.garde_http``) : seuls passent ce poste (bouclage), les services privés configurés du
  cabinet (stockage Nextcloud, moteur d'IA local, index, services privés inscrits) et les serveurs que l'administrateur inscrit ici
  (messagerie du cabinet, par exemple) ; la vérification des mises à jour est refusée aussi.
- **Connexions** (défense en profondeur, sur le modèle du mode Démo ``demo56107``) : résolution de nom et ``connect`` refusés vers tout
  hôte non admis — SMTP, IMAP, transports propres (ChatGPT), bibliothèques tierces compris.
- **Politique des données** (``data_policy5689.evaluer``) : toute destination non locale reçoit le motif ``mode_bunker`` — IA externe,
  MÊME choisie par l'utilisateur, recherche web, connecteurs juridiques (MCP), télémétrie.
- **Connecteurs** (``sources5632.call``) et **navigateur supervisé** (``barriere_reseau56118``) : refusés hors des hôtes admis.
- **Textes** : la vérification à la date utile se fait sur la copie locale des codes (``legi56126``), sans réseau.

Tout est journalisé (activation, désactivation, auteur) ; la désactivation est immédiate. Le message affiché dit ce qui est coupé.
"""
from datetime import datetime, timezone
from html import escape as e
import ipaddress
import json
import os
from pathlib import Path
import socket
import threading

from .common import Stop

FICHIER = 'bunker56126.json'
MOTIF = 'mode_bunker'
MESSAGE = ('Mode Bunker : aucune connexion hors du cabinet (IA externe, recherches et connecteurs en ligne, mises à jour). '
           'Seuls ce poste, l’IA locale et les serveurs du cabinet sont joignables.')
_ETAT = {'cache': {}, 'installe': False, 'resolus': set(), 'origines': {}, 'config': None}
_VERROU = threading.Lock()
BOUCLE = ('127.0.0.1', '::1', 'localhost')


def _chemin(state_dir):
    return Path(str(state_dir or '.')) / FICHIER


def lire(state_dir):
    """État (mis en cache selon la date du fichier) : {actif, depuis, par, serveurs}."""
    p = _chemin(state_dir)
    try:
        st = p.stat()
        cle = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        return {'actif': False, 'depuis': '', 'par': '', 'serveurs': []}
    if _ETAT['cache'].get('cle') != cle:
        try:
            brut = json.loads(p.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            brut = {'actif': True, 'illisible': True}   # fichier illisible : prudence, le Bunker reste fermé
        _ETAT['cache'] = {'cle': cle, 'etat': {'actif': bool(brut.get('actif')), 'depuis': str(brut.get('depuis') or ''), 'par': str(brut.get('par') or ''),
                                               'serveurs': [str(x).strip().lower() for x in (brut.get('serveurs') or []) if str(x).strip()][:20],
                                               'illisible': bool(brut.get('illisible'))}}
    return _ETAT['cache']['etat']


def actif(state_dir):
    return bool(state_dir) and lire(state_dir)['actif']


def _hote(valeur):
    v = str(valeur or '').strip().lower()
    if '://' in v:
        v = v.split('://', 1)[1]
    v = v.split('/', 1)[0]
    if v.startswith('['):
        return v[1:].split(']', 1)[0]
    return v.rsplit(':', 1)[0] if v.count(':') == 1 else v


def hotes_admis(config):
    from .passerelle5689 import services_prives
    config = config or {}
    hotes = set(BOUCLE) | {_hote(x) for x in services_prives(config)}
    hotes |= set(lire(config.get('state_dir'))['serveurs'])
    return {h for h in hotes if h}


def admis(config, hote):
    h = _hote(hote)
    if h in BOUCLE:
        return True
    try:
        if ipaddress.ip_address(h).is_loopback:
            return True
    except ValueError:
        pass
    return h in hotes_admis(config) or h in _ETAT['resolus']


def refuse_http(config, url):
    """Point de passage HTTP : lève ``Stop(mode_bunker)`` pour un hôte non admis quand le Bunker est actif."""
    if config and actif(config.get('state_dir')) and not admis(config, url):
        raise Stop(MOTIF)


def regler(desk, owner, role, actif_, serveurs=None):
    if role != 'administrateur':
        raise Stop('droit_insuffisant')
    liste = [_hote(x) for x in (serveurs if serveurs is not None else lire(desk.c.get('state_dir'))['serveurs'])]
    liste = [x for x in liste if x and len(x) <= 253 and all(c.isalnum() or c in '.-:' for c in x)][:20]
    etat = {'actif': bool(actif_), 'depuis': datetime.now(timezone.utc).isoformat(timespec='seconds') if actif_ else '', 'par': owner if actif_ else '',
            'serveurs': liste}
    p = _chemin(desk.c.get('state_dir'))
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(etat, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, p)
    _ETAT['cache'] = {}
    try:
        desk.audit('bunker56126_' + ('active' if actif_ else 'desactive'), {'serveurs': len(liste)})
    except Exception:   # noqa: BLE001 — le journal ne bloque jamais le réglage
        pass
    armer(desk.c)
    return {'actif': etat['actif'], 'serveurs': liste, 'message': MESSAGE if actif_ else 'Mode Bunker désactivé : les connexions réglées reprennent.'}


# ---------------------------------------------------------------------------------------------------------------- garde des connexions
def _garde():
    cfg = _ETAT['config']
    return bool(cfg) and actif(cfg.get('state_dir'))


def _refuser(quoi):
    raise ConnectionRefusedError(111, 'Mode Bunker : connexion sortante refusée (%s)' % str(quoi)[:80])


def _adresse_admise(adresse):
    if not (isinstance(adresse, tuple) and adresse):
        return True   # socket local (Unix) : jamais vers l'extérieur
    return admis(_ETAT['config'], adresse[0])


def armer(config):
    """Pose une fois par processus les points de contrôle des connexions ; ils ne refusent rien tant que le Bunker n'est pas actif."""
    _ETAT['config'] = config
    with _VERROU:
        if _ETAT['installe']:
            return
        o = _ETAT['origines']
        o['connect'], o['connect_ex'], o['getaddrinfo'], o['create_connection'] = (socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo,
                                                                                    socket.create_connection)

        def connect(self, adresse):
            if _garde() and not _adresse_admise(adresse):
                _refuser(adresse)
            return o['connect'](self, adresse)

        def connect_ex(self, adresse):
            if _garde() and not _adresse_admise(adresse):
                _refuser(adresse)
            return o['connect_ex'](self, adresse)

        def getaddrinfo(hote, *args, **kwargs):
            if _garde() and hote is not None and not admis(_ETAT['config'], hote):
                _refuser(hote)
            res = o['getaddrinfo'](hote, *args, **kwargs)
            if _garde() and hote is not None:
                for r in res:
                    try:
                        _ETAT['resolus'].add(str(r[4][0]).lower())   # adresses d'un hôte admis : admises à la connexion
                    except (IndexError, TypeError):
                        pass
            return res

        def create_connection(adresse, *args, **kwargs):
            if _garde() and not _adresse_admise(adresse):
                _refuser(adresse)
            return o['create_connection'](adresse, *args, **kwargs)
        socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo, socket.create_connection = connect, connect_ex, getaddrinfo, create_connection
        _ETAT['installe'] = True


def section_html(desk, prefix, role):
    etat = lire(desk.c.get('state_dir'))
    try:
        from . import legi56126
        base = legi56126.etat(desk.c)
    except Exception:   # noqa: BLE001
        base = {'articles': 0, 'codes': [], 'importe_le': ''}
    statut = ('<p class="vf-head bad" role="status"><strong>Mode Bunker actif</strong> depuis le %s. %s</p>' % (e(etat['depuis'][:16].replace('T', ' ')), e(MESSAGE))
              if etat['actif'] else '<p class="vf-note">Mode Bunker inactif : les connexions suivent la politique des données du cabinet.</p>')
    copie = ('Copie locale des codes : %d article(s) en versions datées, %d code(s), importée le %s.' % (base['articles'], len(base['codes']), base['importe_le'][:10])
             if base['articles'] else 'Aucune copie locale des codes : en mode Bunker, une règle de droit ne peut pas être lue, donc elle n’est pas écrite.')
    boutons = ''
    if role == 'administrateur':
        boutons = ('<button type="button" class="ax-btn %s m5-post" data-api="m5636/bunker/regler" data-corps="%s">%s</button>'
                   % ('ghost' if etat['actif'] else '', e(json.dumps({'actif': not etat['actif']}), quote=True),
                      'Désactiver le mode Bunker' if etat['actif'] else 'Activer le mode Bunker'))
        if not etat['actif']:
            boutons += (' <button type="button" class="ax-btn ghost m5-post" data-api="m5636/bunker/codes" data-corps="{}">Télécharger la copie locale des '
                        'codes (données ouvertes LEGI, environ 1,2 Go)</button>')
    return ('<section class="vf-panel bk126"><h2>Mode Bunker</h2>%s<p>%s</p><p class="vf-note">Serveurs du cabinet joignables en plus de ce poste et des '
            'services configurés : %s.</p>%s%s</section>' % (statut, e(copie), e(', '.join(etat['serveurs']) or 'aucun'), boutons,
                                                             _corpus_html(desk, role, etat['actif'])))


def _corpus_html(desk, role, bunker_actif):
    """5.6.128 (P5) : décisions et conventions collectives hors ligne, un corpus à la fois (taille réelle connue au téléchargement)."""
    try:
        from . import jurisprudence56128 as J
        etat = J.etat(desk.c)
    except Exception:   # noqa: BLE001
        return ''
    lignes = []
    for c, info in J.CORPUS.items():
        v = etat['corpus'].get(c) or {}
        quoi = ('%d %s, importé le %s' % (v['nombre'], 'convention(s)' if c == 'KALI' else 'décision(s)', v['importe_le'][:10])
                if v.get('nombre') else 'non copié')
        bouton = ''
        if role == 'administrateur' and not bunker_actif:
            bouton = (' <button type="button" class="ax-btn ghost m5-post" data-api="m5636/bunker/corpus" data-corps="%s">%s</button>'
                      % (e(json.dumps({'corpus': c}), quote=True), 'Mettre à jour' if v.get('nombre') else 'Télécharger'))
        lignes.append('<li><strong>%s</strong> : %s.%s</li>' % (e(info['libelle']), e(quoi), bouton))
    place = ('Place libre dans le dossier de données : %.1f Go. Les décisions occupent plusieurs Go par corpus.' % etat['place_libre_go']
             if etat.get('place_libre_go') is not None else 'Les décisions occupent plusieurs Go par corpus.')
    return ('<h3>Décisions et conventions collectives hors ligne</h3><p class="vf-note">Données ouvertes de la DILA (Licence Ouverte). Une décision '
            'citée devient vérifiable sans réseau. %s</p><ul>%s</ul>' % (e(place), ''.join(lignes)))

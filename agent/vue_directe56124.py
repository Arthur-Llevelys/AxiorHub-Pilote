"""5.6.124 (lot 3) : vue en direct du navigateur supervisé, dans la page d'AxiorHub.

Images de l'onglet piloté reçues par le protocole DevTools (``Page.startScreencast``) : aucun VNC, aucun composant téléchargé. La diffusion
ne tourne que si quelqu'un regarde (arrêtée après ``SILENCE`` secondes sans lecture) ; une seule image gardée en mémoire, jamais écrite.

Accès par un jeton court (``DUREE_JETON``) lié à la séance ET à la personne qui l'a demandé : l'image se lit avec ce jeton (balise
``<img>``, qui ne porte pas d'en-tête de sécurité) ; les gestes passent par une requête POST ordinaire (jeton + protection CSRF).

« Prendre la main » dans l'image : clics, molette, touches et texte transmis (``Input.dispatch*``) SEULEMENT quand la main est à l'avocat
et acquittée (``Session.hold`` et ``main_acquittee``) : jamais pendant que l'agent travaille. Le texte n'est jamais saisi dans un champ de
mot de passe (la personne le tape dans la fenêtre du navigateur elle-même) et rien de ce qui est tapé n'est journalisé.
Copier : texte sélectionné dans la page rendu au navigateur de la personne ; Coller : même règle que le texte.
"""
import base64
import hmac
import secrets
import threading
import time

from .common import Stop

DUREE_JETON = 10 * 60          # secondes
SILENCE = 15.0                 # diffusion arrêtée sans lecture depuis ce délai
QUALITE = 60
LARGEUR_MAX = 1280
HAUTEUR_MAX = 900
TEXTE_MAX = 2000
TOUCHES = {'Enter': 13, 'Tab': 9, 'Backspace': 8, 'Escape': 27, 'ArrowLeft': 37, 'ArrowUp': 38, 'ArrowRight': 39, 'ArrowDown': 40,
           'Delete': 46, 'Home': 36, 'End': 35, 'PageUp': 33, 'PageDown': 34}
BOUTONS = ('left', 'right', 'middle')
CHAMP_SECRET_JS = ('(() => { const a = document.activeElement; if (!a) return false; const t = (a.type || "").toLowerCase();'
                   ' const ac = (a.autocomplete || "").toLowerCase(); return t === "password" || ac.includes("one-time-code") ||'
                   ' ac.includes("cc-number") || ac.includes("cc-csc"); })()')
SELECTION_JS = '(() => String(window.getSelection ? window.getSelection() : "").slice(0, 20000))()'

MESSAGES = {
    'vue124_aucune_seance': 'Aucune séance du navigateur supervisé n’est en cours.',
    'vue124_jeton_invalide': 'La vue en direct a expiré : rouvrez-la.',
    'vue124_main_requise': 'Prenez d’abord la main (bouton « Prendre la main ») : l’agent ne doit pas travailler pendant vos gestes.',
    'vue124_champ_secret': 'Champ de mot de passe ou de code : saisissez-le directement dans la fenêtre du navigateur, jamais depuis AxiorHub.',
    'vue124_geste_invalide': 'Geste non reconnu.',
    'vue124_pas_d_image': 'Image pas encore reçue : patientez une seconde.',
    'vue134_coupee': 'La vue en direct est coupée pendant l’étape de la clé. Continuez dans la fenêtre du navigateur.',
}


def message(code):
    return MESSAGES.get(code, code)


class Ecran:
    """Diffusion d'UN onglet (celui que l'agent pilote) ; suit l'onglet quand l'agent en change (``Tab.attach``)."""

    def __init__(self):
        self.verrou = threading.Lock()
        self.tab = None
        self.session_cdp = ''
        self.image = b''
        self.meta = {}
        self.numero = 0
        self.actif = False
        self.vu = 0.0
        self.coupe = False                                # 5.6.134 (lot MCP) : étape d'une clé d'accès : aucune image reçue ni gardée

    def couper(self, oui):
        self.coupe = bool(oui)
        if oui:
            self._arreter()
            with self.verrou:
                self.image = b''

    def suivre(self, tab):
        """Onglet piloté par la séance (au démarrage et après chaque changement d'onglet). La diffusion reprend si quelqu'un regarde."""
        with self.verrou:
            ancien = self.session_cdp
            self.tab = tab
            relancer = self.actif and ancien != getattr(tab, 'session', '')
            if relancer:
                self.actif = False
        if relancer:
            self._demarrer()

    def lacher(self):
        with self.verrou:
            self.tab, self.actif, self.image, self.session_cdp = None, False, b'', ''

    def _demarrer(self):
        tab = self.tab
        if tab is None or self.coupe:
            return False
        try:
            tab.cdp.brancher(('Page.screencastFrame',), self._image)
            tab.cdp.send('Page.startScreencast', {'format': 'jpeg', 'quality': QUALITE, 'maxWidth': LARGEUR_MAX, 'maxHeight': HAUTEUR_MAX,
                                                  'everyNthFrame': 1}, session=tab.session, timeout=10)
        except Exception:   # noqa: BLE001 — navigateur fermé ou onglet changé : la vue le dit, la séance continue
            return False
        with self.verrou:
            self.actif, self.session_cdp = True, tab.session
        return True

    def _arreter(self):
        tab = self.tab
        with self.verrou:
            if not self.actif:
                return
            self.actif = False
        try:
            tab.cdp.envoyer('Page.stopScreencast', {}, session=tab.session)
        except Exception:   # noqa: BLE001
            pass

    def _image(self, msg):
        p = msg.get('params') or {}
        tab = self.tab
        if tab is None or msg.get('sessionId') != getattr(tab, 'session', None):
            return                                        # image d'un ancien onglet : ignorée
        try:
            tab.cdp.envoyer('Page.screencastFrameAck', {'sessionId': p.get('sessionId')}, session=msg.get('sessionId'))
        except Exception:   # noqa: BLE001
            pass
        try:
            donnees = base64.b64decode(p.get('data') or '', validate=True)
        except ValueError:
            return
        with self.verrou:
            if self.coupe:
                return
            self.image, self.meta, self.numero = donnees, dict(p.get('metadata') or {}), self.numero + 1
        if time.monotonic() - self.vu > SILENCE:          # plus personne ne regarde : diffusion arrêtée
            self._arreter()

    def lire(self):
        """Dernière image (JPEG) ; démarre la diffusion à la première lecture."""
        self.vu = time.monotonic()
        if not self.actif:
            self._demarrer()
        with self.verrou:
            return self.image, self.numero, dict(self.meta)


# ================================================================================================ jetons (en mémoire, propres au poste)
_JETONS = {}
_VERROU = threading.Lock()


def jeton(seance_id, personne):
    with _VERROU:
        maintenant = time.time()
        for k in [k for k, v in _JETONS.items() if v[2] < maintenant]:
            _JETONS.pop(k, None)
        valeur = secrets.token_urlsafe(24)
        _JETONS[valeur] = (str(seance_id), str(personne), maintenant + DUREE_JETON)
        return {'jeton': valeur, 'expire_dans': DUREE_JETON}


def verifier(valeur, seance_id, personne):
    with _VERROU:
        for k, (sid, qui, fin) in list(_JETONS.items()):
            if hmac.compare_digest(k, str(valeur or '')):
                if fin < time.time():
                    _JETONS.pop(k, None)
                    break
                if sid == str(seance_id) and qui == str(personne):
                    return True
                break
    raise Stop('vue124_jeton_invalide')


def oublier():
    with _VERROU:
        _JETONS.clear()


# ================================================================================================ séance et gestes
def _seance(mgr, seance_id, personne, role):
    s = getattr(mgr, 'session', None)
    if s is None or s.id != str(seance_id):
        raise Stop('vue124_aucune_seance')
    if s.owner != str(personne) and role != 'administrateur':
        raise Stop('vue124_aucune_seance')               # même réponse qu'une séance absente
    return s


def ecran_de(mgr):
    e = getattr(mgr, 'ecran124', None)
    if e is None:
        e = mgr.ecran124 = Ecran()
    return e


def ouvrir(mgr, seance_id, personne, role):
    _seance(mgr, seance_id, personne, role)
    return jeton(seance_id, personne)


def image(mgr, seance_id, personne, role, valeur):
    _seance(mgr, seance_id, personne, role)
    verifier(valeur, seance_id, personne)
    if ecran_de(mgr).coupe:
        raise Stop('vue134_coupee')
    donnees, numero, meta = ecran_de(mgr).lire()
    if not donnees:
        raise Stop('vue124_pas_d_image')
    return donnees, numero, meta


def _champ_secret(tab):
    try:
        return bool(tab.evaluate(CHAMP_SECRET_JS, timeout=5))
    except Exception:   # noqa: BLE001 — impossible de vérifier : prudence
        return True


def _coord(meta, x, y):
    """Coordonnées de l'image (0..1) vers la page (pixels CSS de la fenêtre)."""
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        raise Stop('vue124_geste_invalide') from None
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise Stop('vue124_geste_invalide')
    largeur = float(meta.get('deviceWidth') or 0)
    hauteur = float(meta.get('deviceHeight') or 0)
    if largeur <= 0 or hauteur <= 0:
        raise Stop('vue124_pas_d_image')
    return x * largeur, y * hauteur


def geste(mgr, seance_id, personne, role, valeur, g):
    """Un geste de la personne qui a la main : ``{type: clic|molette|touche|texte|copier|coller, ...}``. Rend ``{'ok', 'texte'?}``."""
    s = _seance(mgr, seance_id, personne, role)
    verifier(valeur, seance_id, personne)
    if not (s.hold and s.main_acquittee):
        raise Stop('vue124_main_requise')
    e = ecran_de(mgr)
    if e.coupe:
        raise Stop('vue134_coupee')
    tab = e.tab
    if tab is None:
        raise Stop('vue124_pas_d_image')
    sorte = str((g or {}).get('type') or '')
    envoyer = lambda m, p: tab.cdp.send(m, p, session=tab.session, timeout=10)   # noqa: E731
    if sorte == 'clic':
        x, y = _coord(e.meta, g.get('x'), g.get('y'))
        bouton = str(g.get('bouton') or 'left')
        if bouton not in BOUTONS:
            raise Stop('vue124_geste_invalide')
        for t in ('mousePressed', 'mouseReleased'):
            envoyer('Input.dispatchMouseEvent', {'type': t, 'x': x, 'y': y, 'button': bouton, 'clickCount': 1})
        return {'ok': True}
    if sorte == 'molette':
        x, y = _coord(e.meta, g.get('x', 0.5), g.get('y', 0.5))
        try:
            dy = max(-2000.0, min(2000.0, float(g.get('dy') or 0)))
        except (TypeError, ValueError):
            raise Stop('vue124_geste_invalide') from None
        envoyer('Input.dispatchMouseEvent', {'type': 'mouseWheel', 'x': x, 'y': y, 'deltaX': 0, 'deltaY': dy})
        return {'ok': True}
    if sorte == 'touche':
        nom = str(g.get('touche') or '')
        if nom not in TOUCHES:
            raise Stop('vue124_geste_invalide')
        for t in ('rawKeyDown', 'keyUp'):
            envoyer('Input.dispatchKeyEvent', {'type': t, 'key': nom, 'code': nom, 'windowsVirtualKeyCode': TOUCHES[nom]})
        return {'ok': True}
    if sorte in ('texte', 'coller'):
        texte = str(g.get('texte') or '')
        if not texte or len(texte) > TEXTE_MAX or any(ord(c) < 32 and c not in '\n\t' for c in texte):
            raise Stop('vue124_geste_invalide')
        if _champ_secret(tab):
            raise Stop('vue124_champ_secret')
        envoyer('Input.insertText', {'text': texte})
        return {'ok': True}
    if sorte == 'copier':
        return {'ok': True, 'texte': str(tab.evaluate(SELECTION_JS, timeout=5) or '')}
    raise Stop('vue124_geste_invalide')

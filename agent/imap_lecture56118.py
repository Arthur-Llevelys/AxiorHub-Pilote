"""5.6.118 (lot L3, U03) : sessions IMAP de LECTURE reprises d'une requête à l'autre (liste de la boîte, dossiers de la messagerie).

Mesure du banc ``scripts/mesure_ouverture56118.py`` (11 000 courriels, 40 à 80 ms par échange avec le serveur) : chaque ouverture de la
page Courriels ouvrait deux connexions IMAP (liste et dossiers), et chacune payait la connexion TCP, la négociation TLS, LOGIN et LOGOUT,
soit quatre allers-retours sur sept pour la liste et sur cinq pour les dossiers. Une session authentifiée rendue après une LECTURE est
gardée ``GARDE_S`` secondes au plus et reprise par la lecture suivante du même compte (mêmes réglages, même mot de passe) :

- lectures seulement (``boite5625.listing``, ``boite5625.folders``, ``boite56106.dossiers``) : la boîte est toujours examinée en lecture
  seule (EXAMINE) et resélectionnée à chaque reprise ; une action (déplacer, supprimer, marquer, répondre) ouvre toujours sa propre
  connexion, comme avant ;
- au plus ``MAX_PAR_COMPTE`` sessions gardées par compte ; une session inactive depuis plus de ``VERIFIER_APRES_S`` secondes est d'abord
  vérifiée (NOOP) ; une session coupée par le serveur est fermée et la lecture refaite une fois sur une connexion neuve ; une erreur métier
  (``Stop``) ferme la session au lieu de la rendre ;
- les sessions trop anciennes sont fermées (LOGOUT) à la reprise suivante ; un changement de configuration ou de mot de passe (fichier du
  secret modifié) donne une autre clé : l'ancienne session n'est jamais reprise.
"""
import hashlib
import json
import threading
import time
from imaplib import IMAP4   # exceptions seulement : aucune connexion ouverte ici (Mailbox, messagerie du cabinet)
from pathlib import Path

GARDE_S = 45.0
VERIFIER_APRES_S = 15.0
MAX_PAR_COMPTE = 2

_verrou = threading.Lock()
_libres = {}   # clé -> [(Mailbox, rendue_a, connect, classe)]


def _cle(cfg):
    try:
        secret = Path(str(cfg.get('password_file') or '')).stat().st_mtime_ns
    except OSError:
        secret = 0
    brut = json.dumps(cfg, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(brut.encode('utf-8', 'replace')).hexdigest() + ':' + str(secret)


def _fermer(box):
    try:
        box.close()
    except Exception:   # noqa: BLE001 — une session déjà coupée se ferme sans bruit
        pass


def _neuve(cfg):
    from . import mailbox as mbx
    return mbx.Mailbox(cfg)


def prendre(cfg):
    """(session, clé, reprise) : une session gardée du même compte si elle est encore valable, sinon une connexion neuve."""
    from . import mailbox as mbx
    cle = _cle(cfg)
    maintenant = time.monotonic()
    a_fermer, trouvee = [], None
    with _verrou:
        for k in list(_libres):
            garde = []
            for entree in _libres[k]:
                box, quand, connect, classe = entree
                if maintenant - quand > GARDE_S or connect is not mbx.connect or classe is not mbx.Mailbox:
                    a_fermer.append(box)
                elif k == cle and trouvee is None:
                    trouvee = entree
                else:
                    garde.append(entree)
            if garde:
                _libres[k] = garde
            else:
                del _libres[k]
    for box in a_fermer:
        _fermer(box)
    if trouvee is not None:
        box, quand = trouvee[0], trouvee[1]
        if maintenant - quand > VERIFIER_APRES_S:
            try:
                ok = box.conn.noop()[0] == 'OK'
            except Exception:   # noqa: BLE001 — session coupée par le serveur
                ok = False
            if not ok:
                _fermer(box)
                return _neuve(cfg), cle, False
        box.selected, box.validity = '', ''   # resélection obligatoire : rien n'est lu dans l'état d'une requête précédente
        return box, cle, True
    return _neuve(cfg), cle, False


def rendre(box, cle):
    from . import mailbox as mbx
    with _verrou:
        pile = _libres.setdefault(cle, [])
        if len(pile) < MAX_PAR_COMPTE:
            pile.append((box, time.monotonic(), mbx.connect, mbx.Mailbox))
            return
    _fermer(box)


def lire(cfg, fonction):
    """Exécute ``fonction(session)`` (une LECTURE) sur une session reprise ou neuve, puis rend la session. Session reprise coupée par le
    serveur : fermée, et la lecture est refaite une fois sur une connexion neuve."""
    box, cle, reprise = prendre(cfg)
    try:
        resultat = fonction(box)
    except (IMAP4.abort, OSError):
        _fermer(box)
        if not reprise:
            raise
        box = _neuve(cfg)
        try:
            resultat = fonction(box)
        except BaseException:
            _fermer(box)
            raise
    except BaseException:
        _fermer(box)
        raise
    rendre(box, cle)
    return resultat


def vider():
    """Ferme toutes les sessions gardées (arrêt du service, essais)."""
    with _verrou:
        tout = [e[0] for pile in _libres.values() for e in pile]
        _libres.clear()
    for box in tout:
        _fermer(box)

"""Verrou unique des calculs de l'atelier, avec reprise après un arrêt brutal du service.

Le calcul détient le dossier ``calcul.lock``. Tant que le service vit, il en rafraîchit la date toutes les vingt secondes. Un verrou sans
nouvelles depuis cinq minutes, dont le processus de calcul n'existe plus, est un reste : il est levé, et les versions restées « en cours »
passent en échec. Un calcul orphelin encore vivant garde son verrou jusqu'à sa fin."""

from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import threading
import time

from . import calcul129 as K
from .common import private_json

NOM = "calcul.lock"
BATTEMENT = 20
SILENCE = 300
FINALES = {"termine", "echec", "annule", "pret", "planifie"}
# Sous Windows, le Python de calcul est un programme de console : aucune fenêtre ne doit s'ouvrir chez l'avocat.
SANS_FENETRE = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {}


@contextmanager
def battre(verrou):
    fini = threading.Event()

    def boucle():
        while not fini.wait(BATTEMENT):
            try:
                os.utime(verrou)
            except OSError:
                return

    fil = threading.Thread(target=boucle, name="verrou130", daemon=True)
    fil.start()
    try:
        yield
    finally:
        fini.set()
        fil.join(2)


def noter(verrou, pid, **infos):
    private_json(verrou / "pid.json", dict(pid=pid, **infos))


def rendre(verrou):
    (verrou / "pid.json").unlink(missing_ok=True)
    verrou.rmdir()


def reprendre(root):
    """Lève un verrou abandonné. Rend ``True`` si quelque chose a été remis en ordre."""
    from .portable import pid_alive

    verrou = Path(root) / NOM
    try:
        if verrou.is_symlink() or time.time() - verrou.stat().st_mtime < SILENCE:
            return False
        if (verrou / "pid.json").is_file() and pid_alive(K.lire(verrou / "pid.json").get("pid")):
            return False
    except (OSError, ValueError, AttributeError):
        return False
    for d in Path(root).iterdir():
        if not re.fullmatch("[a-f0-9]{24}", d.name) or d.is_symlink():
            continue
        try:
            st = K.lire(d / "etat.json")
            if st["phase"] not in FINALES:
                private_json(d / "etat.json", dict(phase="echec", mode=st.get("mode", ""), code="Processus interrompu"))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    try:
        st = K.lire(Path(root) / "statut130.json")
        if st.get("phase") == "en cours":
            private_json(Path(root) / "statut130.json", dict(st, phase="arrêt ou délai dépassé"))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        rendre(verrou)
    except OSError:
        return False
    return True

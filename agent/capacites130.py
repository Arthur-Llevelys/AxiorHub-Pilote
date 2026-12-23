"""Diagnostic et essais locaux. Pas de dépendance ML dans le processus HTTP."""

from hashlib import sha256
from html import escape as e
from pathlib import Path
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from . import calcul129 as K, verrou130 as V
from .common import Stop, private_json

DELAI = 7 * 86400
TAILLES = {
    "q4-35": (12, 128, 40, 170),
    "q35-9": (8, 28, 16, 46),
    "q35-4": (6, 16, 10, 26),
    "granite-8": (8, 26, 16, 44),
    "granite-3": (6, 14, 10, 24),
}
MODES = {"rapide": "Rapide", "equilibre": "Équilibré", "qualite": "Qualité maximale", "nuit": "Entraînement nocturne"}


def n1(valeur, chiffres=1):
    return ("%.*f" % (chiffres, valeur)).replace(".", ",")


def liste(nom):
    return {k.strip() for k in os.getenv(nom, "").split(",") if k.strip()}


def mesures(root):
    # Une courte série séquentielle. Le cache OS peut accélérer la lecture.
    buf = os.urandom(1024**2)
    a = time.perf_counter()
    for _ in range(32):
        sha256(buf).digest()
    resultat = dict(cpu=round(32 / max(0.000001, time.perf_counter() - a)), coeurs=os.cpu_count() or 1)
    if shutil.disk_usage(root).free < 128 * 1024**2:
        return resultat
    with tempfile.TemporaryFile(dir=root) as f:
        debut = time.perf_counter()
        for _ in range(32):
            f.write(buf)
        f.flush()
        os.fsync(f.fileno())
        milieu = time.perf_counter()
        f.seek(0)
        while f.read(1024**2):
            pass
        fin = time.perf_counter()
    resultat.update(ecriture=round(32 / max(0.000001, milieu - debut)), lecture=round(32 / max(0.000001, fin - milieu)))
    return resultat


def lecture(p):
    try:
        v = K.lire(p)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def signature(cle, cfg, diag):
    mat = [(g["index"], g["nom"], g["pile"], g["total"], g.get("identite"), g.get("versions")) for g in diag["cartes"]]
    return sha256(
        json.dumps([cle, cfg["indices"], cfg["seq"], mat, diag.get("revision"), "130-1"], sort_keys=True).encode()
    ).hexdigest()


def ajoute(diag, root):
    diag["revision"] = os.getenv("AXH_HARDWARE_REVISION", "")
    diag["linux"] = sys.platform == "linux"
    diag["essais"] = lecture(root / "essais130.json")
    diag["statut130"] = lecture(root / "statut130.json")
    diag["capacites"] = lecture(root / "capacites130.json")
    diag["nvme"] = os.getenv("AXH_NVME_READY") == "1"
    return diag


def recu(info, cfg, maintenant):
    return bool(
        info
        and info.get("ok") is True
        and info.get("signature") == cfg["signature"]
        and isinstance(info.get("instant"), (int, float))
        and 0 <= maintenant - info["instant"] < DELAI
        and re.fullmatch("[0-9a-f]{64}", str(info.get("empreinte", "")))
    )


def candidats(diag, capacite=False, essai=False):
    choix, raisons = {}, {}
    for cle in sorted(liste("AXH_ZERO3_PROFILES")):
        m = re.fullmatch(r"([a-z0-9-]+)@([1-9]\d?):(cpu|nvme)", cle)
        if not m or m[1] not in TAILLES:
            continue
        base, n, mode = m[1], int(m[2]), m[3]
        vram, ram, ramnv, disk = TAILLES[base]
        ram = ramnv if mode == "nvme" else ram
        disk = disk if mode == "nvme" else 10
        refus = []
        if not diag.get("linux") or not diag.get("revision"):
            refus.append("Linux et révision matérielle à configurer")
        if base not in diag["bases"]:
            refus.append("poids locaux absents ou incomplets")
        if mode == "nvme" and not diag.get("nvme"):
            refus.append("volume NVMe privé à confirmer")
        if (diag["ram"] or 0) < ram * K.GIO or diag["disque"] < disk * K.GIO:
            refus.append(f"prévoir {ram} Gio de RAM et {disk} Gio de disque libres")
        groupe = []
        for pile in ("ROCm", "CUDA"):
            pool = [
                g
                for g in diag["cartes"]
                if g.get("bf16")
                and g["pile"] == pile
                and g.get("zero")
                and g["total" if capacite else "libre"] >= vram * K.GIO
            ]
            if len({g["index"] for g in pool}) >= n:
                groupe = sorted(pool, key=lambda g: g["index"])[:n]
                break
        if not groupe:
            refus.append(f"{n} GPU compatibles de {vram} Gio libres requis avec DeepSpeed et PEFT")
        if refus:
            raisons[cle] = " · ".join(refus)
            continue
        cfg = dict(
            base=base,
            indices=[g["index"] for g in groupe],
            gpu=groupe[0]["index"],
            pile=groupe[0]["pile"],
            nom=" + ".join(g["nom"] for g in groupe),
            minimum=vram,
            seq=512,
            rang=8,
            lot=1,
            deport=mode,
        )
        cfg["signature"] = signature(cle, cfg, diag)
        if not essai:
            info = diag.get("essais", {}).get(cle, {})
            if not recu(info, cfg, time.time()):
                raisons[cle] = "essai fictif à réussir ou à renouveler"
                continue
            if cle not in liste("AXH_ZERO3_RELEASE"):
                raisons[cle] = "essai réussi · validation technique requise"
                continue
            cfg["empreinte_base"] = info["empreinte"]
        choix[cle] = cfg
    return choix, raisons


def libelle(cle):
    prefix, _, reste = cle.partition("@")
    n, _, off = reste.partition(":")
    titre = K.CAT[prefix].nom + " · " + (n or "1") + " GPU"
    return titre + {"cpu": " + RAM", "nvme": " + RAM + NVMe", "": ""}[off]


def jouer(d, cfg, base, py, env, worker):
    from .nuit129 import visibilite

    cfg = dict(cfg, fin=time.time() + 1800, essai=True)
    visibilite(env, cfg)
    private_json(d / "profil.json", cfg)
    # Lot fabriqué sur place, indépendant de tout collecteur et de tout dossier du cabinet.
    n = max(8, len(cfg.get("indices", [0])) * 2)
    for part, ids in (("train", range(n)), ("test", range(n, n + 2))):
        with (d / (part + ".jsonl")).open("x", encoding="utf8") as f:
            for i in ids:
                pair = [
                    {
                        "role": "user",
                        "content": f"Exercice fictif {i}. Résume le contrat imaginaire en une phrase. Aucun prix communiqué.",
                    },
                    {"role": "assistant", "content": f"Exemple fictif {i} — Le prix reste à confirmer."},
                ]
                f.write(json.dumps({"messages": pair}) + "\n")
    from .atelier129 import disponible

    ram0 = disponible()
    ecart = 0
    debut = time.monotonic()
    p = subprocess.Popen(
        [str(py), "-I", str(worker), "entrainer", str(d), str(base)],
        cwd=d,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        start_new_session=bool(cfg.get("deport")),
        **V.SANS_FENETRE,
    )
    try:
        if (d.parent / V.NOM).is_dir():
            V.noter(d.parent / V.NOM, p.pid)
        while p.poll() is None:
            ram = disponible()
            if ram0 is not None and ram is not None:
                ecart = max(ecart, ram0 - ram)
            if (d.parent / "annuler130").exists() or time.time() > cfg["fin"]:
                (d / "arreter").touch()
                try:
                    p.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
                raise Stop("annule")
            time.sleep(0.5)
    finally:
        fermer_groupe(p, cfg)
    scores = lecture(d / "scores.json")
    etat = lecture(d / "etat.json")
    if (
        p.returncode
        or etat.get("phase") != "termine"
        or not (d / "adaptateur.zip").is_file()
        or not all(math.isfinite(scores.get(k, float("nan"))) for k in ("avant", "apres"))
    ):
        raise Stop(etat.get("code", "calcul"))
    return dict(
        ok=True,
        signature=cfg.get("signature", ""),
        empreinte=K.lire(d / "profil.json")["empreinte_base"],
        instant=time.time(),
        total=time.monotonic() - debut,
        secondes=scores["secondes"],
        pics=scores["pics"],
        exemples=n,
        variation=ecart,
    )


def fermer_groupe(p, cfg):
    if cfg.get("deport") and sys.platform == "linux":
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def lancer(desk, cle):
    from . import atelier129 as A, nuit129 as N
    from .arret5643 import _read

    root = A.racine(desk)
    if root.is_symlink() or _read(desk.c["state_dir"])[0]:
        raise Stop("pause")
    root.mkdir(exist_ok=True, mode=0o700)
    lock = root / "calcul.lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise Stop("occupe") from None
    statut = root / "statut130.json"
    try:
        diag = A.diagnostic(desk)
        profils = {**N.plans(diag), **candidats(diag, essai=True)[0]}
        cfg = profils.get(cle)
        if not cfg:
            raise Stop("materiel")
        cfg["pile"] = next(g["pile"] for g in diag["cartes"] if g["index"] == cfg["gpu"])
        py = A.fixe("AXH_TRAIN_PYTHON")
        base = A.bases().get(cfg["base"])
        if not base or not py:
            raise Stop("materiel")
        (root / "annuler130").unlink(missing_ok=True)
        fichier = root / "essais130.json"
        rapports = lecture(fichier)
        rapports.pop(cle, None)
        private_json(fichier, rapports)
        desk.audit("atelier130_essai", dict(profil=cle))
        private_json(statut, dict(phase="en cours", cle=cle))

        def traiter():
            phase = "échec du calcul"
            try:
                with V.battre(lock), tempfile.TemporaryDirectory(dir=root, prefix="fictif-") as tmp:
                    info = jouer(Path(tmp), cfg, base, py, A.environnement(), A.WORKER)
                rapports[cle] = info
                private_json(fichier, rapports)
                phase = "terminé"
            except Stop as exc:
                phase = {
                    "gpu": "GPU indisponible",
                    "vram": "mémoire vidéo insuffisante",
                    "zero3": "échec de ZeRO-3",
                    "parametre": "un tenseur dépasse la mémoire d’une carte",
                    "tampon": "tampons NVMe trop volumineux",
                    "entete": "poids Safetensors illisibles",
                    "partition": "partition des poids indisponible",
                    "experts": "architecture des experts à valider",
                    "cibles": "couches LoRA introuvables",
                    "adaptateur": "adaptateur incomplet",
                    "annule": "arrêt ou délai dépassé",
                    "longueur": "format de dialogue incompatible",
                    "OutOfMemoryError": "mémoire épuisée",
                }.get(str(exc), "échec du calcul")
            except Exception:
                phase = "environnement ou stockage indisponible"
            finally:
                try:
                    private_json(statut, dict(phase=phase, cle=cle))
                finally:
                    V.rendre(lock)

        threading.Thread(target=traiter, name="essai130", daemon=True).start()
    except Exception:
        lock.rmdir()
        raise


def estimation(info, n):
    duree = info["secondes"] * n / info["exemples"]
    return max(1, math.ceil((duree + max(0, info["total"] - info["secondes"])) / 60))


def priorite(diag, mode):
    if mode not in MODES:
        raise Stop("action")
    diag["mode"] = mode
    if mode == "rapide":
        ordre = sorted(diag["choix"], key=lambda k: K.CAT[k].vram)
        if ordre:
            diag["profil"] = diag["choix"][ordre[0]]
    elif mode == "qualite":
        if diag["choix"]:
            diag["profil"] = max(diag["choix"].values(), key=lambda c: (c["seq"], K.CAT[c["base"]].vram))
    elif mode == "nuit":
        diag["profil"] = None
    return diag


def panneau(diag, form, n=100):
    from .nuit129 import plans

    infos = diag.get("capacites", {})
    html = ['<div class="banc"><h3>Tester les capacités de cet ordinateur</h3>']
    if infos:
        html.append(f'<p>CPU · {int(infos["coeurs"])} processeurs logiques · {int(infos["cpu"])} Mio/s en SHA-256</p>')
        if "lecture" in infos:
            html.append(
                f'<p>Volume de travail · écriture {int(infos["ecriture"])} Mio/s · lecture {int(infos["lecture"])} Mio/s, cache possible</p>'
            )
    statut = diag.get("statut130", {})
    if statut:
        html.append(
            '<p role="status">Dernier essai · ' + e(libelle(statut["cle"])) + " · " + e(statut["phase"]) + "</p>"
        )
    if statut.get("phase") == "en cours":
        html.append(form("annuler130", "Arrêter l’essai"))
    else:
        essais = {**plans(diag), **candidats(diag, essai=True)[0]}
        if essais:
            options = "".join(f'<option value="{e(k)}">{e(libelle(k))}</option>' for k in essais)
            html.append(
                form(
                    "essai130",
                    "Tester avec des exemples fictifs",
                    '<label>Configuration à tester<select name="candidat">'
                    + options
                    + "</select></label><p>Un court entraînement local utilise uniquement des exemples inventés. Le test peut occuper les GPU pendant 30 minutes.</p>",
                )
            )
    for k, i in diag.get("essais", {}).items():
        if i.get("ok") and k in liste("AXH_ZERO3_PROFILES") | set(plans(diag)):
            pics = " / ".join(n1(p / K.GIO) for p in i["pics"])
            html.append(
                f'<p><strong>{e(libelle(k))}</strong></p><p>{i["exemples"]} exemples · {n1(i["total"])} s au total</p>'
                f'<p>Mémoire vidéo au plus haut, par carte · {pics} Gio</p><p>Variation de la RAM libre · {n1(i.get("variation", 0) / K.GIO)} Gio</p>'
                f'<p>Ordre de grandeur pour {n} exemples courts similaires · {estimation(i, n)} min. Les documents longs peuvent demander beaucoup plus de temps.</p>'
            )
    autorises, refus = candidats(diag)
    for cle in autorises:
        html.append("<p>" + e(libelle(cle)) + " · disponible en calcul programmé</p>")
    for cle, motif in refus.items():
        html.append("<p>" + e(libelle(cle)) + " · " + e(motif) + "</p>")
    if not autorises and not refus:
        html.append("<p>Calcul hybride expérimental désactivé. L’installateur doit préparer les profils de déport.</p>")
    html.append(form("actualiser130", "Actualiser les résultats") + "</div>")
    return "".join(html)

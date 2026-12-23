"""Une programmation par version. Le travailleur 1 possède la boucle de réveil."""

from datetime import datetime, timedelta, time as heure
from pathlib import Path
import math
import subprocess
import os
import re
import time

from . import calcul129 as K, verrou130 as V
from .common import Stop, private_json


def plans(diag, capacite=False):
    """Le planning peut anticiper la libération de VRAM. Le départ exige la mémoire libre réelle."""
    from .atelier129 import autorises
    from .capacites130 import candidats

    cartes = diag["cartes"]
    mem = "total" if capacite else "libre"
    dispo = diag["bases"]
    ram = diag["ram"] or 0
    simples, _ = K.controles(
        [dict(g, libre=g[mem]) for g in cartes],
        diag["disque"],
        ram,
        dispo,
        autorises("AXH_TRAIN_QUALIFIED") | set(diag.get("qualifies", ())),
        diag.get("imposees"),
    )
    permis = {s.strip() for s in os.getenv("AXH_SPLIT_QUALIFIED", "").split(",")}
    result = {}
    for k, m in K.CAT.items():
        if k == "q4-35":
            continue
        if k in simples:
            result[k] = simples[k]
        if k not in dispo or ram < m.ram * K.GIO or diag["disque"] < m.disque * K.GIO or m.type_hf == "qwen2":
            continue
        for n in range(2, len(cartes) + 1):
            cle = f"{k}@{n}"
            if cle not in permis:
                continue
            seuil = math.ceil(m.vram / n) + 1
            for pile in ("ROCm", "CUDA"):
                pool = [g for g in cartes if g.get("bf16") and g["pile"] == pile and g[mem] >= seuil * K.GIO]
                groupe = sorted(pool, key=lambda g: -g[mem])[:n]
                if len({g["index"] for g in groupe}) != n:
                    continue
                result[cle] = dict(
                    base=k,
                    gpu=groupe[0]["index"],
                    indices=[g["index"] for g in groupe],
                    nom=" + ".join(g["nom"] for g in groupe),
                    minimum=seuil,
                    seq=min(1024, m.seq),
                    rang=8,
                    lot=1,
                )
                break
    result.update(candidats(diag, capacite)[0])
    return result


def visibilite(env, cfg):
    amd = cfg["pile"] == "ROCm"
    var = "HIP_VISIBLE_DEVICES" if amd else "CUDA_VISIBLE_DEVICES"
    valeur = env.get(var) or (env.get("CUDA_VISIBLE_DEVICES", "") if amd else "")
    table = valeur.split(",") if valeur else []
    ids = cfg.get("indices", [cfg["gpu"]])
    if len(set(ids)) != len(ids) or any(i < 0 or (table and i >= len(table)) for i in ids):
        raise Stop("materiel")
    env[var] = ",".join(table[i] if table else str(i) for i in ids)
    if amd:
        env["CUDA_VISIBLE_DEVICES"] = env[var]
    cfg["index_physique"] = cfg["gpu"]
    cfg["gpu"] = 0


def plage(zone, debut, fin, maintenant):
    if any(not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", v) for v in (debut, fin)) or debut == fin:
        raise Stop("horaire")
    a, b = map(heure.fromisoformat, (debut, fin))
    jour = datetime.fromtimestamp(maintenant, zone).date()
    for delta in (-1, 0, 1):
        date = jour + timedelta(days=delta)
        start = datetime.combine(date, a, zone)
        end = datetime.combine(date + timedelta(days=int(a > b)), b, zone)
        if end.timestamp() <= maintenant:
            continue
        for t in (start, end):
            if datetime.fromtimestamp(t.timestamp(), zone) != t or t.replace(fold=1).utcoffset() != t.utcoffset():
                raise Stop("horaire")
        return start.timestamp(), end.timestamp(), f"{start:%d/%m/%Y %H:%M} → {end:%d/%m/%Y %H:%M} ({zone})"
    raise Stop("horaire")


def autorisation(desk, d):
    from .arret5643 import _read
    from .audiences5688 import role_of, can_see

    f = K.lire(d / "fiche.json")
    owner = f["par"]
    if role_of(desk, owner) != "administrateur" or any(not can_see(desk, owner, mid) for mid in f["dossiers"]):
        raise Stop("change")
    pause, matters = _read(desk.c["state_dir"])
    if pause or any(mid in matters for mid in f["dossiers"]) or (matters and "corrections" in f["sources"]):
        raise Stop("pause")


def programmer(desk, d, data):
    from . import atelier129 as A
    from .juridiction56120 import zone

    lock = d.parent / "calcul.lock"
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        raise Stop("occupe") from None
    try:
        phase = K.lire(d / "etat.json")["phase"]
        if data.get("faire") == "deprogrammer":
            if phase != "planifie":
                raise Stop("action")
            private_json(d / "etat.json", dict(phase="pret"))
            desk.audit("atelier129_deprogrammation", dict(version=d.name))
            return
        if phase != "pret" or (d / "profil.json").exists():
            raise Stop("action")
        n = K.lire(d / "fiche.json")["tailles"]
        if not n["test"] or n["train"] < 10:
            raise Stop("reserve")
        A.revalider(desk, d)
        cle = data.get("plan", "")
        option = plans(A.diagnostic(desk), True).get(cle)
        if option is None:
            raise Stop("materiel")
        debut, fin, texte = plage(zone(desk), data.get("debut", ""), data.get("fin", ""), time.time())
        desk.audit("atelier129_programmation", dict(version=d.name, profil=cle, debut=debut, fin=fin))
        private_json(
            d / "etat.json",
            dict(
                phase="planifie",
                plan=cle,
                debut=debut,
                fin=fin,
                texte=texte,
                signature=option.get("signature"),
                empreinte=option.get("empreinte_base"),
            ),
        )
    finally:
        lock.rmdir()


def surveiller(p, d, cfg, config):
    from .desk import Desk

    # Déclenche un arrêt coopératif puis ferme uniquement le processus de ce lot.
    while True:
        try:
            p.wait(timeout=5)
            return
        except TimeoutError:
            pass
        except subprocess.TimeoutExpired:
            pass
        try:
            if time.time() >= cfg["fin"] or (d / "arreter").exists():
                raise Stop("horaire")
            desk = Desk(config)
            try:
                autorisation(desk, d)
            finally:
                desk.db.close()
        except Exception:
            (d / "arreter").touch()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
            return


def tick(desk):
    from . import atelier129 as A

    root = A.racine(desk)
    if not root.is_dir() or root.is_symlink():
        return
    V.reprendre(root)
    for d in sorted(root.iterdir()):
        if not re.fullmatch("[a-f0-9]{24}", d.name) or d.is_symlink() or not (d / "etat.json").is_file():
            continue
        try:
            st = K.lire(d / "etat.json")
            if st["phase"] != "planifie" or time.time() < st["debut"]:
                continue
            A.lancer(desk, d, "entrainer", st["plan"], nuit=st)
            return
        except (OSError, ValueError, TypeError, KeyError, Stop):
            continue


def boucle(config, stop):
    from .desk import Desk

    while not stop.is_set():
        try:
            root = Path(config["state_dir"]) / "atelier129"
            if root.is_dir() and not root.is_symlink():
                desk = Desk(config)
                try:
                    tick(desk)
                finally:
                    desk.db.close()
        except Exception:
            # Aucun chemin ni donnée personnelle dans les journaux.
            pass
        stop.wait(60)

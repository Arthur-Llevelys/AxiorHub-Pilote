"""5.6.130 : préparer l'ordinateur en un bouton pour « Mon IA entraînée sur mes données ».

Demande de l'avocat du 23 décembre 2026 : « accessible simplement même pour les néophytes ». Un seul travail de fond (``equipement130``) :

1. **logiciel de calcul** : un Unsloth déjà présent avec PyTorch est repris tel quel (jamais modifié) ; sinon le script officiel d'Unsloth
   l'installe avec PyTorch dans un dossier à part d'AxiorHub (``unsloth/entrainement``), sans toucher au moteur local déjà installé ;
2. **modèle de base** : Qwen3.5 4B, ou 2B pour une carte plus petite, à une révision figée ; taille et SHA-256 de chaque fichier contrôlés ;
3. **essai réel** avec douze exemples FICTIFS : apprentissage puis conversion. Cet essai remplace l'autorisation d'un installateur : il ne vaut
   que pour cette carte, ce logiciel et ce modèle (signature), et le dossier d'essai est effacé.

Les variables ``AXH_*`` posées par un installateur gardent la priorité. Rien n'est lancé à l'affichage d'une page."""

from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import time

from . import calcul129 as K, verrou130 as V
from .common import Stop, private_json

JOB = "equipement130"
FICHIER = "equipement130.json"
ETAPES = {
    "en_file": "Préparation en attente",
    "logiciel": "Installation du logiciel de calcul",
    "carte": "Recherche de la carte graphique",
    "modele": "Téléchargement du modèle de base",
    "essai": "Essai d’apprentissage avec des exemples fictifs",
    "conversion": "Essai de conversion pour Ollama et Unsloth",
    "pret": "Ordinateur prêt",
}
# Relevés le 23 décembre 2026 sur l'API de Hugging Face ; Qwen3.5 4B recalculé sur les fichiers reçus. Licence Apache 2.0.
COMMUNS = (
    ("LICENSE", 11544, "bbedc3fda3305820b977265f01b8619d87570a6739de3a5582c3464840f1e57a"),
    ("merges.txt", 3353259, "a9d356d7bdf1ef4949e3e748e95b8e10ad9d4e2e838eddc38a0a7b6b94d1db8d"),
    ("preprocessor_config.json", 390, "27225450ac9c6529872ee1924fcb0962ff5634834f817040f444118116f4e516"),
    ("tokenizer.json", 12807982, "5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42"),
    ("video_preprocessor_config.json", 385, "7768af27c1fafa9cc9011c1dc20067e03f8915e03b63504550e11d5066986d13"),
    ("vocab.json", 6722759, "ce99b4cb2983d118806ce0a8b777a35b093e2000a503ebde25853284c9dfa003"),
)
MODELES = {
    "q35-4": (
        "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a",
        COMMUNS
        + (
            ("chat_template.jinja", 7756, "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715"),
            ("config.json", 3161, "ddc63e1c717afa86c865bb5e01313d89d72bb53b97ad4a8a03ba8510c0621670"),
            ("model.safetensors.index.json", 76196, "cf3f798ee02ba45f9622aa8892a47369ab667d0afbf154ee7c2212de42e6302d"),
            ("tokenizer_config.json", 16710, "316230d6a809701f4db5ea8f8fc862bc3a6f3229c937c174e674ff3ca0a64ac8"),
            (
                "model.safetensors-00001-of-00002.safetensors",
                5329398688,
                "26a93f066e1916adb13453dae5a0c707c0fbc71299ed98779571a907b8e74c61",
            ),
            (
                "model.safetensors-00002-of-00002.safetensors",
                3990429408,
                "cb544bd9bfae93dc59b0f22b292f5933573854a7f9b97835c67060d7d910e188",
            ),
        ),
    ),
    "q35-2": (
        "15852e8c16360a2fea060d615a32b45270f8a8fc",
        COMMUNS
        + (
            ("chat_template.jinja", 7755, "273d8e0e683b885071fb17e08d71e5f2a5ddfb5309756181681de4f5a1822d80"),
            ("config.json", 2908, "ed1c1723241f23f7f4e23430759cbd7dcfb4103cbdfe052bfe7626b57c2615b4"),
            ("model.safetensors.index.json", 64460, "aca8afed9da75b0f050b408d270766fd77627f1af401e240f61c3b47d0db02f9"),
            ("tokenizer_config.json", 16709, "49e2b6e395f959f077f1e992b338919c0d4a9732fc6e613995e06557f843500c"),
            (
                "model.safetensors-00001-of-00001.safetensors",
                4548221488,
                "aa33250c4fc64891ddfaba3a314fd9542ea371843c387178b425fbcc5ed680b1",
            ),
        ),
    ),
}
_COURANT = {}


# ---------------------------------------------------------------------------------------------- état
def racine(state_dir):
    return Path(state_dir).resolve() / "atelier129"


def lire(state_dir):
    try:
        v = K.lire(racine(state_dir) / FICHIER)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def poser(state_dir, **champs):
    root = racine(state_dir)
    if root.is_symlink():
        raise Stop("illisible")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    v = lire(state_dir)
    v.update(champs)
    private_json(root / FICHIER, v)
    charger(state_dir)
    return v


def charger(state_dir):
    """Équipement trouvé par AxiorHub, relu à chaque demande : ``valeur`` le rend quand l'installateur n'a rien posé."""
    v = lire(state_dir)
    _COURANT.clear()
    _COURANT.update(v)
    return v


def valeur(nom):
    return os.environ.get(nom) or str((_COURANT.get("outils") or {}).get(nom) or "")


# ---------------------------------------------------------------------------------------------- outils déjà présents
def _python(foyer):
    for rel in ("unsloth_studio/Scripts/python.exe", "unsloth_studio/bin/python", "Scripts/python.exe", "bin/python"):
        p = foyer / rel
        if p.is_file():
            return p
    return None


def _avec_torch(python):
    """PyTorch installé à côté de ce Python, sans lancer aucun programme."""
    env = python.parent.parent
    motifs = ("Lib/site-packages/torch/version.py", "lib/python3*/site-packages/torch/version.py")
    return any(any(env.glob(m)) for m in motifs)


def _llama(foyer):
    for d in (foyer / "llama.cpp", foyer.parent / "llama.cpp"):
        if (d / "convert_hf_to_gguf.py").is_file() and K.quantifieur(d):
            return d
    return None


def foyers(state_dir):
    from .unsloth_poste56122 import dossier

    return [dossier(state_dir) / "entrainement", Path.home() / ".unsloth" / "studio", dossier(state_dir) / "studio"]


def chercher(state_dir):
    """Outils utilisables déjà présents : ``AXH_TRAIN_PYTHON``, ``AXH_LLAMA_CPP``, ``AXH_OLLAMA``, ``AXH_MODELS``."""
    out = {"AXH_MODELS": str(racine(state_dir) / "bases")}
    for foyer in foyers(state_dir):
        py = _python(foyer)
        if py and "AXH_TRAIN_PYTHON" not in out and _avec_torch(py):
            out["AXH_TRAIN_PYTHON"] = str(py)
        llama = _llama(foyer)
        if llama and "AXH_LLAMA_CPP" not in out:
            out["AXH_LLAMA_CPP"] = str(llama)
        if "AXH_LLAMA_CPP" in out and "AXH_TRAIN_PYTHON" in out:
            break
    try:
        from .ia_locale56108 import Sonde

        exe = Sonde().executable()
        if exe.get("chemin"):
            out["AXH_OLLAMA"] = exe["chemin"]
    except Exception:  # noqa: BLE001 — sonde indisponible : Ollama n'est pas proposé
        pass
    return out


# ---------------------------------------------------------------------------------------------- modèle de base
def elements(cle):
    from .installation_moteur56118 import HOTES_HF, URL_HF

    revision, fichiers = MODELES[cle]
    depot = K.CAT[cle].depot
    return [
        dict(
            id=nom,
            nom=nom,
            url=URL_HF % (depot, revision, nom),
            taille=octets,
            sha256=somme,
            hotes=HOTES_HF,
            cible=("bases", K.BASES[cle], nom),
        )
        for nom, octets, somme in fichiers
    ]


def taille(cle):
    return sum(x[1] for x in MODELES[cle][1])


def proposer(cartes):
    """Sélectionner selon la mémoire libre, en conservant la cause d’un refus."""
    utiles = [g for g in cartes if g.get("bf16")]
    if not utiles:
        return None, None
    g = max(utiles, key=lambda x: min(x["libre"], x["total"]))
    for cle in ("q35-4", "q35-2"):
        if min(g["libre"], g["total"]) >= K.CAT[cle].vram * K.GIO:
            return cle, g
    return None, g


# ---------------------------------------------------------------------------------------------- autorisation par l'essai
def signature(cle, cartes):
    g = max((x for x in cartes if x.get("bf16")), key=lambda x: x["libre"], default=None)
    if g is None:
        return ""
    corps = [cle, MODELES.get(cle, ("",))[0], g["nom"], g["pile"], g["total"], g.get("versions"), g.get("identite") or g["index"], "130-3"]
    return sha256(json.dumps(corps, sort_keys=True).encode()).hexdigest()


def qualifiees_par_carte(cartes):
    """Associer chaque autorisation locale à la seule carte qui a passé l’essai."""
    return {k:g["index"] for g in cartes for k in qualifies([g])}


def qualifies(cartes):
    """Modèles dont l'essai fictif a réussi sur CETTE carte avec CE logiciel."""
    recus = _COURANT.get("essais") or {}
    return {
        k
        for k, r in recus.items()
        if k in K.CAT and r.get("ok") is True and r.get("signature") and r["signature"] == signature(k, cartes)
    }


def convertis():
    recus = _COURANT.get("essais") or {}
    return {k for k, r in recus.items() if k in K.CAT and r.get("ok") is True and r.get("conversion") is True}


def pret(etat):
    r = (etat.get("essais") or {}).get(etat.get("modele"), {})
    return bool(etat.get("etape") == "pret" and not etat.get("erreur") and r.get("ok") and r.get("conversion"))


# ---------------------------------------------------------------------------------------------- demande
def _job(desk):
    return desk.db.execute(
        "SELECT id FROM jobs WHERE kind=? AND status IN ('pending','running','suspended','cancel_requested') ORDER BY id DESC LIMIT 1",
        (JOB,),
    ).fetchone()


def en_cours(desk):
    return _job(desk) is not None


def demander(desk, owner):
    from .moteur56118 import version_installation

    if version_installation(desk.c) == "serveur":
        raise Stop("serveur130")
    desk.db.execute("BEGIN IMMEDIATE")
    try:
        if _job(desk):
            raise Stop("occupe")
        job = desk.enqueue(JOB, {"par": str(owner)[:120]}, transactional=True, origin="user")
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job, {})
    poser(desk.c["state_dir"], etape="en_file", erreur="", recu=0, total=0)
    desk.audit("equipement130_demande", {"par": str(owner)[:80]})
    return job


# ---------------------------------------------------------------------------------------------- travail de fond
def _installer(desk, verifier):
    """Script officiel d'Unsloth, AVEC PyTorch, dans un dossier à part. Empreinte journalisée ; hôte et taille contrôlés."""
    from . import unsloth_poste56122 as U
    from .installation_moteur56118 import plateforme

    state_dir = desk.c["state_dir"]
    permis, code = U.sortie_permise(desk)
    if not permis:
        raise Stop(code)
    plat = plateforme(desk.c)
    if plat not in U.SCRIPTS or plat.startswith("macos"):
        raise Stop("carte130")
    url, nom = U.SCRIPTS[plat]
    script = U.dossier(state_dir) / "script-entrainement" / nom
    empreinte, _ = U.telecharger_script(url, script)
    U._journal(state_dir, "Logiciel d’entraînement : script officiel d’Unsloth, empreinte SHA-256 %s." % empreinte)
    desk.audit("equipement130_script", {"empreinte": empreinte})
    verifier()
    foyer = U.dossier(state_dir) / "entrainement"
    foyer.mkdir(parents=True, exist_ok=True)
    env = U._env_installation(state_dir)
    env.pop("UNSLOTH_NO_TORCH", None)
    env["UNSLOTH_STUDIO_HOME"] = str(foyer.resolve())
    env["UNSLOTH_NONINTERACTIVE"] = "1"
    code, _sortie = U._executer(U.argv_script(plat, script), env)
    U._journal(state_dir, "Logiciel d’entraînement : script terminé (code %d)." % code)
    if code != 0:
        raise Stop("installation130")


def _fictifs(debut=0, nombre=12):
    """Douze échanges entièrement inventés : l'essai ne touche aucune donnée du cabinet."""
    out = []
    for i in range(debut, debut + nombre):
        nom = "Dossier fictif n° %d" % (i + 1)
        q = "%s. Quel est l’objet du dossier ?" % nom
        a = "%s : litige fictif portant sur une livraison de %d chaises, audience imaginaire du %d mars." % (nom, 10 + i, i + 1)
        out.append({"messages": [{"role": "user", "content": q}, {"role": "assistant", "content": a}]})
    return out


def _calculer(d, mode, base, env, verifier):
    """Un calcul de l'essai dans le Python de calcul ; arrêté si le travail est annulé."""
    from .atelier129 import WORKER

    p = subprocess.Popen(
        [valeur("AXH_TRAIN_PYTHON"), "-I", str(WORKER), mode, str(d), str(base)],
        cwd=d,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **V.SANS_FENETRE,
    )
    fin = time.time() + 5400
    try:
        V.noter(d.parent / V.NOM, p.pid, version=d.name)
        while p.poll() is None:
            verifier()
            if time.time() > fin:
                raise Stop("essai130")
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                continue
    except BaseException:
        p.kill()
        p.wait()
        raise
    st = K.lire(d / "etat.json")
    if st.get("phase") != "termine":
        from .monia130 import ARRETS

        raise Stop(ARRETS.get(st.get("code"), "essai130"))
    return st


def essayer(desk, cle, cartes, verifier, etape):
    from . import atelier129 as A, nuit129 as N

    root = racine(desk.c["state_dir"])
    verrou = root / V.NOM
    try:
        verrou.mkdir(mode=0o700)
    except FileExistsError:
        raise Stop("occupe") from None
    d = root / ("essai-" + secrets.token_hex(6))
    try:
        with V.battre(verrou):
            d.mkdir(mode=0o700)
            lignes = [json.dumps(x, ensure_ascii=False) + "\n" for x in _fictifs()]
            (d / "train.jsonl").write_text("".join(lignes), encoding="utf-8")
            temoins = [json.dumps(x, ensure_ascii=False) + "\n" for x in _fictifs(12, 3)]
            (d / "test.jsonl").write_text("".join(temoins), encoding="utf-8")
            retenu, g = proposer(cartes)
            if retenu != cle:
                raise Stop("vram130")
            cfg = dict(K.DOSSIERS, base=cle, gpu=g["index"], nom=g["nom"], seq=K.CAT[cle].seq, lot=1, passes=2, pile=g["pile"])
            env = A.environnement()
            N.visibilite(env, cfg)
            private_json(d / "profil.json", cfg)
            private_json(d / "etat.json", dict(phase="demarrage", mode="entrainer"))
            base = A.bases().get(cle)
            if not base:
                raise Stop("base130")
            etape("essai")
            st = _calculer(d, "entrainer", base, env, verifier)
            conversion = False
            if A.convertisseur():
                etape("conversion")
                if (A.disponible() or 0) < 1.7 * K.CAT[cle].ram * K.GIO:  # même règle que ``atelier129.lancer``
                    raise Stop("ram")
                _calculer(d, "convertir", base, env, verifier)
                conversion = True
            if not conversion:
                raise Stop("convertisseur130")
            return dict(
                ok=True,
                conversion=conversion,
                signature=signature(cle, cartes),
                carte=g["nom"],
                vram=max(st.get("pics") or [0]),
                secondes=round(float(st.get("par_exemple") or 0) or float(st.get("secondes") or 0) / (12 * cfg["passes"]), 2),
                le=desk.now(),
            )
    finally:
        shutil.rmtree(d, ignore_errors=True)  # dossier créé ici, exemples fictifs seulement
        V.rendre(verrou)


def job(desk, args):
    from . import atelier129 as A
    from . import installation_moteur56118 as I
    from .pause5629 import checkpoint

    state_dir = desk.c["state_dir"]

    def verifier():
        checkpoint(desk)

    def etape(nom, **plus):
        verifier()
        poser(state_dir, etape=nom, **plus)

    try:
        etape("logiciel", erreur="", recu=0, total=0)
        outils = chercher(state_dir)
        if not os.environ.get("AXH_TRAIN_PYTHON") and "AXH_TRAIN_PYTHON" not in outils:
            if I._espace_libre(racine(state_dir)) < 60 * K.GIO:
                raise Stop("espace130")
            _installer(desk, verifier)
            outils = chercher(state_dir)
            if "AXH_TRAIN_PYTHON" not in outils:
                raise Stop("installation130")
        etape("carte", outils=outils)
        cartes = A.diagnostic(desk)["cartes"]
        cle, g = proposer(cartes)
        if cle is None:
            if g is not None and g["total"] >= K.CAT["q35-2"].vram * K.GIO:
                raise Stop("vram130")
            raise Stop("carte130" if g is None else "vram_total130")
        poser(state_dir, carte=g["nom"], vram_totale=g["total"], modele=cle)
        if not A.convertisseur():
            raise Stop("convertisseur130")
        if cle not in A.bases():
            # Les poids d’un dépôt externe en lecture seule relèvent de l’installateur.
            if os.environ.get("AXH_MODELS") and Path(os.environ["AXH_MODELS"]).resolve() != (racine(state_dir) / "bases").resolve():
                raise Stop("base130")
            if I._espace_libre(racine(state_dir)) < taille(cle) + K.CAT[cle].disque * K.GIO:
                raise Stop("espace130")
            permis, code = I.telechargement_permis(desk)
            if not permis:
                raise Stop(code)
            etape("modele", recu=0, total=taille(cle))
            suivi = [0, 0.0]

            def progres(n):
                suivi[0] += n
                if time.monotonic() - suivi[1] > 2:
                    suivi[1] = time.monotonic()
                    poser(state_dir, recu=suivi[0])

            for el in elements(cle):
                I.telecharger(racine(state_dir), el, verifier, progres)
        recu = essayer(desk, cle, cartes, verifier, etape)
        essais = dict(lire(state_dir).get("essais") or {})
        essais[cle] = recu
        poser(state_dir, etape="pret", essais=essais, erreur="", le=desk.now())
        desk.audit("equipement130_pret", {"modele": cle, "carte": g["nom"], "conversion": recu["conversion"]})
        return {"pret": True, "modele": cle, "conversion": recu["conversion"]}
    except (OSError, ValueError, subprocess.SubprocessError) as ex:
        poser(state_dir, etape="echec", erreur="installation130")
        raise Stop("installation130") from ex
    except Stop as ex:
        poser(state_dir, etape="echec", erreur=str(ex).split(":")[0])
        raise

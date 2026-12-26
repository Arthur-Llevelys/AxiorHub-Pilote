"""Point d'entrée authentifié de l'atelier. Exécution sur l'hôte du moteur."""

from contextlib import contextmanager
from datetime import datetime, timezone
from html import escape
import hmac
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import threading
import time
from . import nuit129 as N, capacites130 as H
from urllib.parse import parse_qs

from . import calcul129 as K, corpus129 as C, equipement130 as Q, verrou130 as V
from .common import HTTP, Stop, private_json
from .desk import Desk
from .web567 import actor

ROUTE = "/modele-cabinet"
WORKER = Path(__file__).with_name("calcul129.py").resolve()
END = {"termine", "echec", "annule", "pret"}
MSG = {
    "horaire": "Créneau invalide ou ambigu lors du changement d’heure. Modifiez les heures.",
    "pause": "Pause IA en cours.",
    "ram": "Mémoire vive disponible insuffisante pour fusionner ce modèle sur le processeur.",
    "espace": "Espace disque insuffisant pour la fusion et la conversion.",
    "sources": "Choisissez au moins une source.",
    "dossiers": "Sélectionnez un dossier autorisé avec un document relu ou un courriel envoyé.",
    "memoire": "La mémoire est désactivée ou illisible. Seules les trames générales restent accessibles.",
    "vide": "Aucun exemple utilisable. Vérifiez la sélection, la mémoire et les exclusions.",
    "limite_dossiers": "Trop de passages pour un même entraînement. Choisissez moins de dossiers.",
    "limite": "Plus de 300 exemples. Réduisez la sélection pour permettre une relecture intégrale.",
    "selection": "Cochez les exemples à retenir et confirmez leur relecture.",
    "change": "Les sources ou leurs autorisations ont changé. Recommencez la préparation.",
    "materiel": "Aucun profil disponible. Vérifiez le moteur, la carte, le modèle local et le disque.",
    "reserve": "Il faut au moins dix exemples d’apprentissage et un exemple témoin indépendant.",
    "occupe": "Calcul en cours ou verrou résiduel. Actualisez le suivi avant de réessayer.",
    "export": "L’export demande une amélioration mesurée, llama.cpp et Ollama sur cette machine.",
    "introuvable": "Version indisponible.",
    "politique_entrainement_illisible": "Les exclusions du cabinet sont illisibles.",
    "action": "Action indisponible pour cette version.",
    "illisible": "Opération interrompue. Vérifiez les données et le service local.",
}
PHASE = {
    "planifie": "Entraînement programmé",
    "pret": "Jeu prêt",
    "demarrage": "Démarrage",
    "chargement": "Chargement de la base",
    "evaluation": "Évaluation initiale",
    "entrainement": "Apprentissage",
    "fusion": "Fusion de l’adaptateur",
    "conversion": "Conversion en GGUF",
    "import": "Import dans Ollama",
    "echec": "Échec du calcul",
    "annule": "Calcul annulé",
    "termine": "Calcul terminé",
}


def e(value):
    return escape(str(value), quote=True)


def date(desk, valeur):
    """Date lisible (JJ/MM/AAAA HH:MM), au fuseau du cabinet, d'un horodatage enregistré en temps universel."""
    from .juridiction56120 import zone

    try:
        quand = datetime.fromisoformat(str(valeur or "").replace("Z", "+00:00"))
    except ValueError:
        return str(valeur or "")
    if quand.tzinfo is None:
        quand = quand.replace(tzinfo=timezone.utc)
    return quand.astimezone(zone(desk)).strftime("%d/%m/%Y %H:%M")


def racine(desk):
    return Path(desk.c["state_dir"]).resolve() / "atelier129"


def environnement():
    keep = (
        "PATH",
        "HOME",
        "USERPROFILE",
        "SystemRoot",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "APPDATA",
        "LOCALAPPDATA",
        "WINDIR",
        "LD_LIBRARY_PATH",
        "CUDA_HOME",
        "ROCM_PATH",
        "CUDA_VISIBLE_DEVICES",
        "HIP_VISIBLE_DEVICES",
        "ROCR_VISIBLE_DEVICES",
        "AXH_LLAMA_CPP",
        "AXH_OLLAMA",
        "LANG",
        "USERNAME",
        "USER",
        "LOGNAME",
        "SYSTEMDRIVE",
        "PROGRAMDATA",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
    )
    env = {k: os.environ[k] for k in keep if k in os.environ}
    # PyTorch s'arrête si aucun nom d'utilisateur n'est défini (constaté le 23 décembre 2026) : la carte paraissait alors absente.
    env.setdefault("USERNAME" if os.name == "nt" else "USER", "axiorhub")
    env.update({k: v for k in ("AXH_LLAMA_CPP", "AXH_OLLAMA") if (v := Q.valeur(k))})
    env.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_DATASETS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        UNSLOTH_DISABLE_STATISTICS="1",
        WANDB_DISABLED="true",
        TOKENIZERS_PARALLELISM="false",
    )
    return env


def fixe(nom):
    chemin = Path(Q.valeur(nom))
    return chemin if chemin.is_absolute() and chemin.is_file() else None


def autorises(variable):
    return {k.strip() for k in os.getenv(variable, "").split(",")} & K.CAT.keys()


def valide(base, m):
    try:
        config = K.lire(base / "config.json")
        if not isinstance(config, dict) or config.get("model_type") != m.type_hf or config.get("quantization_config"):
            return False
        if not (base / "tokenizer_config.json").is_file():
            return False
        index = base / "model.safetensors.index.json"
        if index.is_file():
            morceaux = set(K.lire(index)["weight_map"].values())
            return bool(morceaux) and all(
                Path(f).name == f and f.endswith(".safetensors") and (base / f).is_file() for f in morceaux
            )
        return (base / "model.safetensors").is_file()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def bases():
    root = Path(Q.valeur("AXH_MODELS"))
    if not root.is_absolute():
        return {}
    return {k: root / v for k, v in K.BASES.items() if valide(root / v, K.CAT[k])}


def convertisseur():
    """llama.cpp présent : script de conversion et ``llama-quantize``."""
    chemin = Path(Q.valeur("AXH_LLAMA_CPP"))
    return bool(chemin.is_absolute() and (chemin / "convert_hf_to_gguf.py").is_file() and K.quantifieur(chemin))


def outils():
    return bool(fixe("AXH_OLLAMA") and convertisseur())


def adresse_ollama(desk):
    """Ollama des réglages, sur cet ordinateur ou le réseau du cabinet seulement : l'IA entraînée contient des données de clients."""
    url = str((desk.c.get("ollama") or {}).get("url") or "http://127.0.0.1:11434")
    try:
        HTTP(url, local_only=True)  # même règle que les questions posées ensuite ; aucun appel
    except Stop:
        raise Stop("ollama_distant130") from None
    return url


def importable(desk):
    try:
        return bool(outils() and adresse_ollama(desk))
    except Stop:
        return False


def disponible():
    """RAM libre en octets, si la mesure est disponible (Windows ou Linux)."""
    try:
        if os.name == "nt":
            import ctypes

            class Etat(ctypes.Structure):
                _fields_ = [
                    ("longueur", ctypes.c_uint32),
                    ("charge", ctypes.c_uint32),
                    ("total", ctypes.c_uint64),
                    ("libre", ctypes.c_uint64),
                    ("suite", ctypes.c_uint64 * 5),
                ]

            m = Etat()
            m.longueur = ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return int(m.libre)
        else:
            for ligne in Path("/proc/meminfo").read_text().splitlines():
                if ligne.startswith("MemAvailable:"):
                    return int(ligne.split()[1]) * 1024
    except (OSError, ValueError, AttributeError):
        pass
    return None


def diagnostic(desk):
    Q.charger(desk.c["state_dir"])
    py = fixe("AXH_TRAIN_PYTHON")
    disque = shutil.disk_usage(racine(desk).parent).free
    cartes = []
    info = "Environnement de calcul à configurer par l’installateur."
    if py:
        try:
            r = subprocess.run(
                [str(py), "-I", str(WORKER), "sonde"],
                env=environnement(),
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=90,
                check=True,
                **V.SANS_FENETRE,
            )
            import json

            cartes = json.loads(r.stdout.rsplit(b"AXH129=", 1)[1].splitlines()[0])
            info = "Calcul PyTorch vérifié." if cartes else "PyTorch ne voit aucune carte exploitable."
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            info = "Sonde indisponible. Vérifiez les pilotes et l’environnement de calcul."
    dispo = bases()
    ram = disponible()
    explicites = autorises("AXH_TRAIN_QUALIFIED")
    imposees = {k:i for k,i in Q.qualifiees_par_carte(cartes).items() if k not in explicites}
    qualifies = explicites | imposees.keys()
    choix, refus = K.controles(cartes, disque, ram, dispo, qualifies, imposees)
    return H.ajoute(
        dict(
            choix=choix,
            refus=refus,
            info=info,
            cartes=cartes,
            disque=disque,
            ram=ram,
            profil=next(iter(choix.values()), None),
            bases=list(dispo),
            qualifies=sorted(qualifies), imposees=imposees,
        ),
        racine(desk),
    )


def sauvegarder(desk, owner, data):
    if data.get("accord") != "oui":
        raise Stop("selection")
    if data.get("faire") == "valider_style131":
        from .pieces131 import verifier_style
        verifier_style(data)
    src = data.get("source", [])
    ids = data.get("dossier", [])
    origines = {}
    masquer = data.get("masquer") == "oui"
    corpus, _ = C.fabrique(desk, src, ids, origines=origines, masquer=masquer)
    if C.empreinte(corpus) != data.get("empreinte"):
        raise Stop("change")
    keep = data.get("garder", [])
    jeux = C.partage(corpus, keep)
    if data.get("faire") == "valider_style131" and (len(jeux["train"].splitlines()) < 10 or not jeux["test"]):
        raise Stop("reserve")
    ident = secrets.token_hex(12)
    root = racine(desk)
    if root.is_symlink():
        raise Stop("illisible")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    d = root / ident
    d.mkdir(mode=0o700)
    try:
        for nom, raw in jeux.items():
            with (d / (nom + ".jsonl")).open("xb") as f:
                os.chmod(f.name, 0o600)
                f.write(raw)
        meta = {
            "par": owner,
            "sources": src,
            "style131": data.get("faire") == "valider_style131",
            "dossiers": ids,
            "empreinte": data["empreinte"],
            "retenus": keep,
            "masquer": masquer,
            "sommes": {k: C.sha(v) for k, v in jeux.items()},
            "courriels": {k: origines[k] for k in keep if k in origines},
            "tailles": {k: v.count(b"\n") for k, v in jeux.items()},
            "date": desk.now(),
        }
        private_json(d / "fiche.json", meta)
        private_json(d / "etat.json", {"phase": "pret"})
        desk.audit("atelier129_validation", {"version": ident, "par": owner, "tailles": meta["tailles"]})
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    return ident


def version(desk, owner, ident):
    if racine(desk).is_symlink() or not re.fullmatch("[a-f0-9]{24}", ident):
        raise Stop("introuvable")
    d = racine(desk) / ident
    if not d.is_dir() or d.is_symlink() or K.lire(d / "fiche.json")["par"] != owner:
        raise Stop("introuvable")
    return d


def revalider(desk, d):
    m = K.lire(d / "fiche.json")
    if m.get("simple"):
        from .monia130 import controler

        return controler(desk, d, m)
    # Un jeu validé avant ce choix (sans la clé « masquer ») était pseudonymisé.
    corpus, _ = C.fabrique(desk, m["sources"], m["dossiers"], retenus=set(m["retenus"]), masquer=m.get("masquer", True))
    # Le jeu relu n'a pas bougé, chaque exemple encore présent est identique, et seul un courriel arrivé au terme de sa conservation manque.
    if any(not C.echu(desk, m["courriels"].get(k) or ("", "", "9")) for k in set(m["retenus"]) - corpus.keys()):
        raise Stop("change")
    lignes = set()
    for name, somme in m["sommes"].items():
        brut = (d / (name + ".jsonl")).read_bytes()
        if C.sha(brut) != somme:
            raise Stop("change")
        lignes.update(brut.splitlines())
    if any(C.encode({"messages": x[2]}) not in lignes for x in corpus.values()):
        raise Stop("change")


def scores(d):
    return K.lire(d / "scores.json") if (d / "scores.json").is_file() else None


def gain(d):
    s = scores(d)
    return bool(s and s["apres"] < s["avant"])


def selection(diag, attendu):
    cfg = diag["profil"] if attendu is None else diag["choix"].get(attendu)
    if not cfg or cfg["base"] not in K.CAT or (attendu is not None and cfg["base"] != attendu):
        raise Stop("materiel")
    return dict(cfg)


def exportable(k):
    return k != "q4-35" and k in autorises("AXH_GGUF_QUALIFIED") | Q.convertis()


def lancer(desk, d, mode, attendu=None, nuit=None):
    Q.charger(desk.c["state_dir"])
    verrou = d.parent / "calcul.lock"
    try:
        verrou.mkdir(mode=0o700)
    except FileExistsError:
        raise Stop("occupe") from None
    transmis = False
    try:
        actuel = K.lire(d / "etat.json")
        if nuit is not None:
            if actuel != nuit or actuel["phase"] != "planifie" or mode != "entrainer" or attendu != actuel["plan"]:
                raise Stop("action")
            if time.time() >= nuit["fin"]:
                private_json(
                    d / "etat.json",
                    dict(
                        phase="pret",
                        code="Créneau terminé sans lancement. Vérifiez le matériel, les droits et la pause IA.",
                    ),
                )
                return
            if time.time() < nuit["debut"]:
                raise Stop("horaire")
            N.autorisation(desk, d)
        elif actuel["phase"] not in END:
            raise Stop("occupe")
        revalider(desk, d)
        if mode == "entrainer":
            if (d / "profil.json").exists():
                raise Stop("action")
            n = K.lire(d / "fiche.json")["tailles"]
            if n["train"] < 10 or not n["test"]:
                raise Stop("reserve")
            diag = diagnostic(desk)
            if nuit is None:
                cfg = selection(diag, attendu)
            else:
                cfg = N.plans(diag).get(attendu)
                if not cfg:
                    raise Stop("materiel")
                if cfg.get("deport") and (
                    cfg["signature"] != nuit.get("signature") or cfg["empreinte_base"] != nuit.get("empreinte")
                ):
                    raise Stop("change")
                cfg["fin"] = nuit["fin"]
                N.autorisation(desk, d)
                revalider(desk, d)
                if time.time() >= cfg["fin"]:
                    raise Stop("horaire")
            fiche = K.lire(d / "fiche.json")
            if fiche.get("simple"):
                cfg.update(K.DOSSIERS, passes=int(fiche["passes"]), jeu_revu=bool(fiche.get("controle130")))
            cfg["pile"] = next(g["pile"] for g in diag["cartes"] if g["index"] == cfg["gpu"])
        elif mode in ("ollama", "convertir"):
            if not (outils() if mode == "ollama" else convertisseur()) or not gain(d) or actuel.get("modele"):
                raise Stop("export")
            cfg = K.lire(d / "profil.json")
            if not exportable(cfg["base"]) or not cfg.get("empreinte_base"):
                raise Stop("export")
            m = K.CAT[cfg["base"]]
            if not (d / "cabinet.gguf").is_file():  # déjà converti : il ne reste que l'import
                if (disponible() or 0) < 1.7 * m.ram * K.GIO:  # mesuré : 16 Go pris au plus par Qwen3.5 4B (ram=12)
                    raise Stop("ram")
                if shutil.disk_usage(d).free < m.disque * K.GIO:
                    raise Stop("espace")
        else:
            raise Stop("action")
        py = fixe("AXH_TRAIN_PYTHON")
        base = bases().get(cfg["base"])
        if not base or not py:
            raise Stop("materiel")
        env = environnement()
        # Le même Ollama que celui des réglages : c'est lui qui répondra ensuite dans AxiorHub.
        if mode == "ollama":
            env["OLLAMA_HOST"] = adresse_ollama(desk)
        cfg = dict(cfg)
        if mode == "entrainer":
            N.visibilite(env, cfg)
            private_json(d / "profil.json", cfg)
        (d / "arreter").unlink(missing_ok=True)
        (d / "comparaison130.json").unlink(missing_ok=True)
        private_json(d / "etat.json", dict(phase="demarrage", mode=mode))
        desk.audit("atelier129_" + mode, dict(version=d.name, base=cfg["base"]))

        def surveiller():
            p = None
            try:
                p = subprocess.Popen(
                    [str(py), "-I", str(WORKER), mode, str(d), str(base)],
                    cwd=d,
                    start_new_session=bool(mode == "entrainer" and cfg.get("deport")),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    **V.SANS_FENETRE,
                )
                try:
                    V.noter(verrou, p.pid, version=d.name)
                finally:
                    with V.battre(verrou):
                        if nuit is None:
                            p.wait()
                        else:
                            N.surveiller(p, d, cfg, desk.c)
            finally:
                try:
                    if p and mode == "entrainer":
                        H.fermer_groupe(p, cfg)
                    if K.lire(d / "etat.json")["phase"] not in END:
                        private_json(
                            d / "etat.json",
                            dict(
                                phase="annule" if (d / "arreter").exists() else "echec",
                                mode=mode,
                                code="Processus interrompu",
                            ),
                        )
                finally:
                    V.rendre(verrou)
                if mode == "entrainer":
                    from .monia130 import enchainer

                    enchainer(config, d)

        config = desk.c
        threading.Thread(target=surveiller, daemon=True, name="atelier129").start()
        transmis = True
    finally:
        if not transmis:
            if (d / "etat.json").exists() and K.lire(d / "etat.json")["phase"] == "demarrage":
                private_json(d / "etat.json", dict(phase="echec", mode=mode, code="Démarrage interrompu"))
            verrou.rmdir()


@contextmanager
def exclusif(d):
    """Aucun calcul ne démarre pendant une écriture sur cette version."""
    verrou = d.parent / "calcul.lock"
    try:
        verrou.mkdir(mode=0o700)
    except FileExistsError:
        raise Stop("occupe") from None
    try:
        yield
    finally:
        verrou.rmdir()


def effacer(desk, owner, d):
    with exclusif(d):
        if K.lire(d / "etat.json")["phase"] not in END:
            raise Stop("occupe")
        shutil.rmtree(d)
    desk.audit("atelier129_effacement", {"version": d.name, "par": owner})


def telecharger(desk, d, action):
    if K.lire(d / "etat.json")["phase"] not in END:
        raise Stop("occupe")
    revalider(desk, d)
    if action == "studio":
        nom = "train.jsonl"
    elif action == "lora" and scores(d):
        nom = "adaptateur.zip"
    elif action == "gguf" and (d / "cabinet.gguf").is_file() and gain(d):
        nom = "cabinet.gguf"
    else:
        raise Stop("action")
    p = d / nom
    if not p.is_file() or p.is_symlink():
        raise Stop("introuvable")
    desk.audit("atelier129_export", {"version": d.name, "format": action})

    def flux():
        with p.open("rb") as f:
            yield from iter(lambda: f.read(1024 * 1024), b"")

    return dict(
        status="200 OK",
        kind="application/octet-stream",
        length=p.stat().st_size,
        stream=flux(),
        headers=[("Content-Disposition", 'attachment; filename="axh-' + d.name + "-" + nom + '"')],
    )


def hidden(k, v):
    return '<input type="hidden" name="%s" value="%s">' % (e(k), e(v))


def bouton(prefix, csrf, action, label, contenu="", ident=""):
    return (
        '<form action="'
        + e(prefix + ROUTE)
        + '" method="post">'
        + hidden("csrf", csrf)
        + hidden("faire", action)
        + hidden("version", ident)
        + contenu
        + '<button type="submit">'
        + e(label)
        + "</button></form>"
    )


def catalogue(diag):
    lignes = []
    for k in (*diag["choix"], *diag["refus"]):
        m = K.CAT[k]
        if m.type_hf == "qwen2" and k not in diag["choix"]:
            continue
        dispo = k in diag["choix"]
        style = "dispo" if dispo else "attente"
        raison = diag["refus"].get(k, "Disponible")
        lignes.append(
            f'<article class="{style}"><strong>{e(m.nom)}</strong><small>{e(m.moteur)} · {e(m.precision)} · {m.vram} Gio de VRAM</small><span>{e(raison)}</span></article>'
        )
    autres = "".join("<li>" + e(nom) + " · <code>" + e(tag) + "</code></li>" for nom, tag in K.COMPARAISON.items())
    return (
        "<details><summary>Voir les modèles et les conditions</summary><div class=grille>"
        + "".join(lignes)
        + "</div><h3>Autres bases pour comparer dans Ollama</h3><p>Références à tester séparément, sans téléchargement ni entraînement intégré.</p><ul>"
        + autres
        + "</ul></details>"
    )


def radios(diag):
    lignes = []
    for k, cfg in diag["choix"].items():
        m = K.CAT[k]
        coche = " checked" if k == diag["profil"]["base"] else ""
        lignes.append(
            f'<label><input type="radio" name="attendu" value="{e(k)}"{coche} required> <strong>{e(m.nom)}</strong> · {e(m.moteur)} · {e(m.precision)} · {cfg["seq"]} jetons<br>'
            + (
                "Export Ollama activé après contrôle"
                if exportable(k)
                else "Adaptateur LoRA · conversion Ollama à valider"
            )
            + "</label>"
        )
    return "<fieldset><legend>Choisissez la base de cette version</legend>" + "".join(lignes) + "</fieldset>"


def horaires(desk, diag, form):
    from .juridiction56120 import zone

    disponibles = N.plans(diag, True)
    if not disponibles:
        return "<p>Aucune configuration validée pour le calcul différé sur cet hôte.</p>"
    options = []
    for cle, cfg in disponibles.items():
        seuil = cfg.get("minimum", K.CAT[cfg["base"]].vram)
        texte = H.libelle(cle) + f" · {seuil} Gio libres par carte"
        options.append(f'<option value="{e(cle)}">{e(texte)}</option>')
    return (
        '<div class="nuit"><h3>Programmer un entraînement</h3><p>Une seule exécution sur le poste ou serveur actuel. Les options tiennent compte de la capacité totale de chaque carte. La mémoire libre sera vérifiée au départ.</p>'
        + form(
            "programmer",
            "Programmer ce créneau",
            '<label>Modèle et matériel<select name="plan" required>'
            + "".join(options)
            + "</select></label>"
            + '<div class="heures"><label>Début <input type="time" name="debut" value="23:00" required></label><label>Fin <input type="time" name="fin" value="06:00" required></label></div>'
            + "<p>Fuseau du cabinet · "
            + e(str(zone(desk)))
            + "</p><p>Le créneau en cours est utilisable immédiatement. Le service de traitement doit rester actif. Une pause IA peut empêcher le départ. À la fin du créneau, le calcul est interrompu, sans reprise automatique.</p>",
        )
        + "</div>"
    )


def rendu(desk, owner, prefix, csrf, ident="", preview=None, diag=None, erreur="", style131=False):
    from .dossiers130 import disponibles

    def form(action, label, body=""):
        return bouton(prefix, csrf, action, label, body, ident)

    url = e(prefix + ROUTE) + "?vue=avancee"
    out = [
        '<p class="ac129"><a href="' + e(prefix + ROUTE) + '">Revenir au parcours simple</a></p>',
        '<div class="ac129"><header><p>AXIORHUB &nbsp; / &nbsp; IA DU CABINET</p><h1>Mon IA entraînée sur mes données</h1>',
        "<p>Réglages avancés · choix du modèle, des sources, des exemples un par un et du matériel.</p></header>",
    ]
    if erreur:
        out.append('<p role="alert">' + e(MSG.get(erreur, MSG["illisible"])) + "</p>")
    out.append(
        "<section><h2>1 · Vérifier la machine</h2><p>Le calcul utilise les cartes du poste ou du serveur qui exécute AxiorHub. Le profil immédiat utilise une seule carte. Le calcul programmé permet aussi de répartir un modèle sur plusieurs cartes validées.</p>"
    )
    if diag:
        out.append('<p role="status">%s</p><p>Disque disponible · %d Gio</p>' % (e(diag["info"]), diag["disque"] // K.GIO))
        ram = "inconnue" if diag.get("ram") is None else H.n1(diag["ram"] / K.GIO) + " Gio"
        out.append("<p>RAM disponible · " + e(ram) + " · Bases locales · " + str(len(diag["bases"])) + "</p>")
        for g in diag["cartes"]:
            out.append(
                "<p>%s · %s · %s Gio libres sur %s</p>"
                % (e(g["nom"]), e(g["pile"]), H.n1(g["libre"] / K.GIO), H.n1(g["total"] / K.GIO))
            )
        cfg = diag["profil"]
        out.append(
            (
                "<strong class=proposition>Profil proposé · %s · %s · %d jetons</strong>"
                % (e(K.CAT[cfg["base"]].nom), K.CAT[cfg["base"]].precision, cfg["seq"])
            )
            if cfg
            else "<strong>Mode nocturne · choisissez le créneau après validation des exemples.</strong>"
            if diag.get("mode") == "nuit"
            else "<strong>Préparation et export pour Unsloth Studio uniquement en mode immédiat.</strong>"
        )
        out.append(catalogue(diag))
        nombre = K.lire(version(desk, owner, ident) / "fiche.json")["tailles"]["train"] if ident else 100
        out.append(H.panneau(diag, form, nombre))
    mode = (diag or {}).get("mode", "equilibre")
    priorites = "".join(
        f'<option value="{k}"' + (" selected" if mode == k else "") + f">{e(v)}</option>" for k, v in H.MODES.items()
    )
    out.append(
        form(
            "diagnostic",
            "Tester les capacités de mon ordinateur",
            '<label>Priorité<select name="mode">'
            + priorites
            + "</select></label><p>Le mode rapide privilégie une faible consommation de VRAM. Le mode qualité privilégie la longueur des exemples puis la taille du profil. La qualité juridique reste à évaluer.</p>",
        )
        + "</section>"
    )
    if preview:
        corpus, exclus, src, ids, masquer = preview
        body = hidden("empreinte", C.empreinte(corpus)) + (hidden("masquer", "oui") if masquer else "")
        body += "".join(hidden("source", x) for x in src) + "".join(hidden("dossier", x) for x in ids)
        out.append(
            "<section><h2>2 · Relire les exemples</h2><p>%d proposés · %d écartés au filtrage</p>"
            % (len(corpus), sum(exclus.values()))
        )
        out.append("<p>" + e(" · ".join("%s (%d)" % (k, v) for k, v in exclus.items())) + "</p>")
        out.append(
            "<p>Les noms sont masqués. Contrôlez les informations qui permettraient quand même de reconnaître un client.</p>"
            if masquer
            else "<p>Les vraies données sont gardées. Ne transmettez à personne ces exemples ni le modèle entraîné.</p>"
        )
        for n, (key, (_, cat, pair)) in enumerate(corpus.items(), 1):
            body += (
                "<article><details><summary>%d · %s</summary><b>Demande</b><pre>%s</pre><b>Réponse</b><pre>%s</pre></details>"
                % (n, e(C.CHOIX[cat]), e(pair[0]["content"]), e(pair[1]["content"]))
            )
            body += (
                '<label><input type="checkbox" name="garder" value="' + key + '"> Retenir cet exemple</label></article>'
            )
        body += '<label><input type="checkbox" required name="accord" value="oui"> J’ai relu et autorisé chaque exemple retenu.</label>'
        out.append(form("valider_style131" if style131 else "valider", "Valider le jeu", body) + '<a href="' + url + '">Recommencer</a></section>')
    elif not ident:
        out.append(
            "<section><h2>2 · Choisir les sources</h2><p>Les dossiers réservés ou exclus sont écartés. Les courriels reçus, les échanges entre avocats, les secrets de connexion et les pièces brutes ne sont jamais repris.</p>"
        )
        body = "".join(
            '<label><input type="checkbox" name="source" value="%s"> %s</label>' % (k, e(v)) for k, v in C.CHOIX.items()
        )
        ids = sorted(set(C.dossiers(desk)) | set(disponibles(desk)))
        body += "<details><summary>Dossiers disponibles (%d)</summary>" % len(ids)
        body += "".join(
            '<label><input type="checkbox" name="dossier" value="%s"> %s</label>' % (e(x), e(x)) for x in ids
        )
        body += "</details><p>Pour les documents relus et les courriels envoyés, cochez aussi les dossiers souhaités. Seuls les fichiers accessibles localement sont lus. Les corrections sont sélectionnées séparément.</p><p>Les courriels viennent de la mémoire des envois du compte du cabinet, sans le texte cité ni la signature. Le jeu validé est une copie conservée jusqu’à ce que vous l’effaciez.</p>"
        body += '<label><input type="checkbox" name="masquer" value="oui"> Masquer les noms, coordonnées et montants</label>'
        out.append(form("preparer", "Préparer et relire", body) + "</section>")
    if ident:
        d = version(desk, owner, ident)
        fiche = K.lire(d / "fiche.json")
        st = K.lire(d / "etat.json")
        n = fiche["tailles"]
        out.append(
            "<section><h2>3 · Entraîner et comparer</h2><p>%s · %d exemples pour apprendre · %d pour comparer</p>"
            % (e(date(desk, fiche["date"])), n["train"], n["test"])
        )
        out.append('<strong role="status">' + e(PHASE.get(st["phase"], "Inconnu")) + "</strong>")
        if st.get("total"):
            out.append(
                '<progress max="%d" value="%d"></progress> %d / %d' % (st["total"], st["pas"], st["pas"], st["total"])
            )
        if st.get("code"):
            out.append(
                "<p>"
                + e(
                    {
                        "longueur": "Exemple trop long ou format de conversation incompatible. Vérifiez le modèle et la sélection.",
                        "vram": "Mémoire vidéo disponible insuffisante.",
                        "zero3": "Échec du moteur hybride. Vérifiez la pile DeepSpeed, la mémoire et le profil avec l’installateur.",
                        "base": "La base a changé depuis l’apprentissage. Restaurez la révision initiale pour la fusion.",
                        "OutOfMemoryError": "Mémoire insuffisante. Libérez la carte ou choisissez un modèle plus petit pour un nouveau lot.",
                    }.get(st["code"], st["code"])
                )
                + "</p>"
            )
        if (d / "profil.json").exists():
            profil = K.lire(d / "profil.json")
            out.append("<p>Base · " + e(K.CAT[profil["base"]].nom) + " · " + e(profil["nom"]) + "</p>")
        if st["phase"] == "planifie":
            out.append(
                "<p>"
                + e(st["texte"])
                + " · "
                + e(H.libelle(st["plan"]))
                + "</p><p>Le service vérifie la disponibilité chaque minute. Les pauses IA et les exclusions restent prioritaires.</p>"
                + form("deprogrammer", "Annuler la programmation")
            )
        elif st["phase"] not in END:
            out.append('<p><a href="' + e(prefix + ROUTE) + "?version=" + ident + '">Actualiser le suivi</a></p>')
            out.append(
                "<p>Arrêt demandé. Attendez la fin de l’étape.</p>"
                if (d / "arreter").exists()
                else form("arreter", "Arrêter après cette étape")
            )
        else:
            if st["phase"] == "pret":
                if not n["test"] or n["train"] < 10:
                    out.append("<p>" + e(MSG["reserve"]) + "</p>")
                elif not diag:
                    out.append(
                        "<p>Analysez le matériel pour choisir le modèle compatible.</p>"
                        + form("diagnostic", "Vérifier avant de lancer")
                    )
                elif diag["profil"]:
                    out.append(
                        form(
                            "entrainer",
                            "Entraîner le modèle sélectionné",
                            radios(diag)
                            + "<p>La carte disponible et la base locale seront vérifiées à nouveau. Une passe sur les exemples, sans changer le modèle en service.</p>",
                        )
                    )

                if diag and n["test"] and n["train"] >= 10:
                    out.append(horaires(desk, diag, form))
            out.append(
                form(
                    "studio",
                    "Télécharger les exemples pour Unsloth Studio",
                    "<p>Fichier sensible. Importez le JSONL uniquement dans une instance approuvée. Le jeu témoin reste ici.</p>",
                )
            )
            s = scores(d)
            if s:
                out.append(
                    "<p>Erreur de prédiction sur le lot témoin · avant %s · après %s. Plus bas est préférable. Ce score ne mesure pas la qualité juridique.</p>"
                    % (H.n1(s["avant"], 4), H.n1(s["apres"], 4))
                )
                out.append(form("lora", "Télécharger l’adaptateur LoRA"))
                if st.get("modele"):
                    out.append(
                        "<p>Modèle de test ajouté à Ollama · <strong>"
                        + e(st["modele"])
                        + "</strong></p>"
                        + form("gguf", "Télécharger le GGUF")
                    )
                elif not gain(d):
                    out.append("<p>Pas de gain mesuré. Import dans Ollama désactivé.</p>")
                elif not exportable(profil["base"]) or not profil.get("empreinte_base"):
                    out.append(
                        "<p>Conversion Ollama non validée pour cette base ou empreinte absente. L’adaptateur reste disponible.</p>"
                    )
                elif outils() and not (d / "Modelfile").exists():
                    out.append(
                        form(
                            "ollama",
                            "Créer un modèle de test dans Ollama",
                            '<label><input type="checkbox" name="accord" value="oui" required> J’autorise l’accès au modèle par les utilisateurs de cette instance Ollama locale.</label>',
                        )
                    )
                else:
                    out.append("<p>" + e(MSG["export"]) + "</p>")
            out.append(
                form(
                    "effacer",
                    "Effacer cette version de l’atelier",
                    '<label><input type="checkbox" name="accord" value="oui" required> Supprimer le jeu et les fichiers de calcul. Les copies téléchargées et Ollama restent séparés.</label>',
                )
            )
        out.append('<a href="' + url + '">Préparer une autre version</a></section>')
    root = racine(desk)
    if root.is_dir() and not root.is_symlink():
        liens = []
        for d in root.iterdir():
            if re.fullmatch("[a-f0-9]{24}", d.name) and not d.is_symlink() and (d / "fiche.json").is_file():
                m = K.lire(d / "fiche.json")
                if m.get("par") == owner and not m.get("simple"):
                    liens.append((m["date"], d.name))
        if liens:
            out.append(
                "<section><h2>Mes versions</h2>"
                + "".join(
                    '<p><a href="%s?version=%s">%s · %s</a></p>' % (e(prefix + ROUTE), k, e(date(desk, quand)), k[:8])
                    for quand, k in sorted(liens, reverse=True)
                )
                + "</section>"
            )
    out.append('<a href="' + e(prefix) + '/parametres">Retour aux paramètres</a></div>')
    return "".join(out)


def route_atelier(env, cfg, auth, prefix, method, args, shell):
    def refus(code="403 Forbidden"):
        return dict(status=code, kind="text/plain; charset=utf-8", body="Accès indisponible.")

    owner, role = actor(env)
    if cfg.get("demo56107") and method == "POST":
        return refus()
    if (
        role != "administrateur"
        or env.get("axiorhub.nc_origin")
        or env.get("axiorhub.jeton5688")
        or str(env.get("HTTP_AUTHORIZATION", "")).lower().startswith("bearer ")
        or not auth.get("csrf")
    ):
        return refus()
    if method not in ("GET", "POST"):
        return refus("405 Method Not Allowed")
    data = {}
    if method == "POST":
        try:
            n = int(env.get("CONTENT_LENGTH") or 0)
            if (
                not 0 < n <= 260000
                or env.get("HTTP_ORIGIN") != auth["origin"]
                or env.get("CONTENT_TYPE", "").split(";")[0] != "application/x-www-form-urlencoded"
            ):
                return refus()
            form = parse_qs(env["wsgi.input"].read(n).decode(), max_num_fields=4000)
            data = {k: v if k in ("source", "garder", "dossier", "groupe", "ecarter") else v[0] for k, v in form.items()}
            if not hmac.compare_digest(data.get("csrf", ""), auth["csrf"]):
                return refus()
        except (ValueError, TypeError):
            return refus()
    from . import monia130 as S

    def page(status, body, tete="", titre=""):
        html = shell(
            titre or S.TITRE,
            body,
            prefix,
            auth["csrf"],
            "/parametres",
            head='<link rel="stylesheet" href="' + e(prefix) + '/static/atelier129.css">' + tete,
        )
        return dict(status=status, kind="text/html; charset=utf-8", body=html)

    desk = Desk(cfg)
    try:
        try:
            ident = str((data if method == "POST" else args).get("version", ""))
            if ident:
                version(desk, owner, ident)
            if (method == "GET" and args.get("vue") in ("proces132", "proces132js", "proces132css")) or (method == "POST" and data.get("faire") == "proces132"):
                from . import proces132
                if not proces132.ouvert(desk, owner):      # contrôle du serveur : menu, lien direct, formulaire et fichiers de la page
                    return page("403 Forbidden", proces132.ferme(prefix))
                return proces132.route(desk, owner, prefix, auth["csrf"], args, data)
            from . import parcours132 as P132
            if (method == "GET" and args.get("vue") == "cabinet132") or (method == "POST" and data.get("faire") in P132.POSTS):
                resultat = page(*P132.page(desk, owner, prefix, auth["csrf"], data, args, env, auth))
                resultat["headers"] = [("Cache-Control", "no-store, private"), ("Referrer-Policy", "same-origin")]
                return resultat
            if (method == "GET" and args.get("vue") == "penal") or (method == "POST" and data.get("faire") in ("penal_test", "penal_lire")):
                from . import penal130   # « no-referrer » ferait envoyer « Origin: null » : le formulaire de la page serait refusé
                resultat = page(*penal130.page(desk, owner, prefix, auth["csrf"], data))
                resultat["headers"] = [("Cache-Control", "no-store, private"), ("Referrer-Policy", "same-origin")]
                return resultat
            if (method == "GET" and args.get("vue") == "pieces131") or (method == "POST" and data.get("faire") == "pieces131"):
                from . import pieces131
                resultat = page(*pieces131.page(desk, owner, prefix, auth["csrf"], data))
                resultat["headers"] = [("Cache-Control", "no-store, private"), ("Referrer-Policy", "same-origin")]
                return resultat
            if (method == "GET" and args.get("vue") == "pages133") or (method == "POST" and data.get("faire") == "pages133"):
                from . import pages133
                if method == "GET" and args.get("image"):
                    return pages133.image(desk, owner, args)
                resultat = page(*pages133.page(desk, owner, prefix, auth["csrf"], data if method == "POST" else args, method == "POST"))
                resultat["headers"] = [("Cache-Control", "no-store, private"), ("Referrer-Policy", "same-origin")]
                return resultat
            if (method == "GET" and args.get("vue") == "alre134") or (method == "POST" and data.get("faire") == "alre134"):   # 5.6.134 (ALRE-2)
                from . import ecran_alre134
                from .ia_locale56108 import _ecrire_config
                resultat = page(*ecran_alre134.page(desk, owner, role, prefix, auth["csrf"], data if method == "POST" else args, method == "POST",
                                               lambda modele: _ecrire_config(desk, env, {"rag.embedding_model": modele})))
                resultat["headers"] = [("Cache-Control", "no-store, private"), ("Referrer-Policy", "same-origin")]
                return resultat
            if (method == "GET" and args.get("vue") == "versions133") or (method == "POST" and data.get("faire") == "versions133"):
                from . import versions133
                resultat = page(*versions133.page(desk, owner, prefix, auth["csrf"], data if method == "POST" else args))
                resultat["headers"] = [("Cache-Control", "no-store, private"), ("Referrer-Policy", "same-origin")]
                return resultat
            diag = preview = None
            V.reprendre(racine(desk))
            Q.charger(cfg["state_dir"])
            d = version(desk, owner, ident) if ident else None
            fiche = K.lire(d / "fiche.json") if d else {}
            simple = bool(fiche.get("simple")) or (
                not ident and args.get("vue") != "avancee" and (method == "GET" or data.get("faire") in S.ACTIONS)
            )
            if simple:
                reponse = S.repondre(desk, owner, prefix, auth["csrf"], d, data, method)
                if isinstance(reponse, dict):
                    return reponse
                return page(*reponse)
            if method == "POST":
                action = data.get("faire")
                if action in ("diagnostic", "actualiser130", "essai130", "annuler130"):
                    root = racine(desk)
                    if root.is_symlink():
                        raise Stop("illisible")
                    if action == "diagnostic":
                        root.mkdir(exist_ok=True, mode=0o700)
                        private_json(root / "capacites130.json", H.mesures(root))
                    elif action == "essai130":
                        H.lancer(desk, data.get("candidat", ""))
                    elif action == "annuler130":
                        if H.lecture(root / "statut130.json").get("phase") != "en cours":
                            raise Stop("action")
                        (root / "annuler130").touch()
                    diag = H.priorite(diagnostic(desk), data.get("mode", "equilibre"))
                elif action == "style131":
                    from .pieces131 import sources_style
                    src = sources_style(data)
                    preview = (*C.fabrique(desk, src, [], masquer=True), src, [], True)
                    ident = ""
                elif action == "preparer":
                    src, ids = data.get("source", []), data.get("dossier", [])
                    masquer = data.get("masquer") == "oui"
                    preview = (*C.fabrique(desk, src, ids, masquer=masquer), src, ids, masquer)
                    ident = ""
                else:
                    if action in ("valider", "valider_style131"):
                        ident = sauvegarder(desk, owner, data)
                    else:
                        d = version(desk, owner, ident)
                        if action in ("studio", "lora", "gguf"):
                            return telecharger(desk, d, action)
                        if action in ("programmer", "deprogrammer"):
                            N.programmer(desk, d, data)
                        elif action == "entrainer" or (action == "ollama" and data.get("accord") == "oui"):
                            lancer(desk, d, action, data.get("attendu", ""))
                        elif action == "arreter" and K.lire(d / "etat.json")["phase"] not in END:
                            (d / "arreter").touch()
                            desk.audit("atelier129_arret", {"version": ident, "par": owner})
                        elif action == "effacer" and data.get("accord") == "oui":
                            effacer(desk, owner, d)
                            ident = ""
                        else:
                            raise Stop("action")
                    url = prefix + ROUTE + ("?version=" + ident if ident else "")
                    return dict(status="303 See Other", headers=[("Location", url)], kind="text/plain", body="")
            body = rendu(desk, owner, prefix, auth["csrf"], ident, preview, diag, style131=data.get("faire") == "style131")
            status = "200 OK"
        except (Stop, ValueError, OSError, KeyError, TypeError, C.sqlite3.Error) as ex:
            if str(ex) == "introuvable":
                return refus("404 Not Found")
            status = "422 Unprocessable Entity"
            body = (
                '<div class="ac129"><p role="alert">'
                + e(S.message(ex))
                + '</p><a href="'
                + e(prefix + ROUTE)
                + '">Retour à l’atelier</a></div>'
            )
        return page(status, body)
    finally:
        desk.db.close()

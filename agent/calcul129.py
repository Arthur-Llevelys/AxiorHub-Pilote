"""Processus autonome du venv Unsloth. Aucune dépendance ML dans le processus web."""

import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import zipfile

from typing import NamedTuple


GIO = 1024**3
# « Mon IA entraînée sur mes données » : réglages mesurés le 23 décembre 2026 (Qwen3.5 4B, carte de 16 Go). Avec ceux de l'atelier (rang 8, 1e-4,
# correction tous les quatre exemples), le vocabulaire est appris mais aucun fait n'est retenu.
DOSSIERS = dict(rang=16, taux=2e-4, accumulation=1, ecarter_longs=True)
# Ollama : version minimale et format de dialogue du modèle officiel de la même famille (relevés sur ollama.com/library/qwen3.5). Une version plus
# ancienne importe le fichier sans erreur, puis refuse de le lancer (constaté avec la 0.22).
FORMATS_OLLAMA = {"qwen3_5": ((0, 30), "qwen3.5")}


class Modele(NamedTuple):
    nom: str
    depot: str
    type_hf: str
    moteur: str
    vram: int
    ram: int
    disque: int
    seq: int
    ollama: str

    @property
    def precision(self):
        return "QLoRA 4 bits" if self.type_hf == "qwen2" else "LoRA BF16"


# L'ordre sert à départager les profils. Aucun classement de qualité juridique.
CAT = {
    "q35-9": Modele("Qwen3.5 9B", "Qwen/Qwen3.5-9B", "qwen3_5", "Unsloth", 24, 24, 72, 2048, "qwen3.5:9b"),
    "granite-8": Modele(
        "IBM Granite 4.1 8B", "ibm-granite/granite-4.1-8b", "granite", "PEFT", 22, 24, 68, 2048, "granite4.1:8b"
    ),
    "ministral-8": Modele(
        "Mistral · Ministral 3 8B",
        "mistralai/Ministral-3-8B-Instruct-2512-BF16",
        "mistral3",
        "Unsloth",
        24,
        24,
        76,
        2048,
        "ministral-3:8b",
    ),
    "q35-4": Modele("Qwen3.5 4B", "Qwen/Qwen3.5-4B", "qwen3_5", "Unsloth", 12, 12, 36, 1024, "qwen3.5:4b"),
    "ministral-3": Modele(
        "Mistral · Ministral 3 3B",
        "mistralai/Ministral-3-3B-Instruct-2512-BF16",
        "mistral3",
        "Unsloth",
        12,
        12,
        36,
        1024,
        "ministral-3:3b",
    ),
    "granite-3": Modele(
        "IBM Granite 4.1 3B", "ibm-granite/granite-4.1-3b", "granite", "PEFT", 10, 12, 30, 1024, "granite4.1:3b"
    ),
    "gemma-e2b": Modele(
        "Google Gemma 4 E2B", "google/gemma-4-E2B-it", "gemma4", "Unsloth", 12, 16, 44, 1024, "gemma4:e2b"
    ),
    "q35-2": Modele("Qwen3.5 2B", "Qwen/Qwen3.5-2B", "qwen3_5", "Unsloth", 7, 8, 20, 1024, "qwen3.5:2b"),
    "standard": Modele(
        "Qwen2.5 7B · ancien", "Qwen/Qwen2.5-7B-Instruct", "qwen2", "Unsloth", 14, 16, 52, 2048, "qwen2.5:7b"
    ),
    "leger": Modele(
        "Qwen2.5 1,5B · ancien", "Qwen/Qwen2.5-1.5B-Instruct", "qwen2", "Unsloth", 6, 6, 14, 1024, "qwen2.5:1.5b"
    ),
}
CAT["q4-35"] = Modele("Qwen4 35B-A3B", "Qwen/Qwen4-35B-A3B", "qwen4_moe", "ZeRO-3", 12, 40, 170, 512, "qwen4:35b-a3b")
BASES = {k: m.depot.split("/")[1] for k, m in CAT.items()}
COMPARAISON = {
    "Qwen4 35B-A3B": "qwen4:35b-a3b",
    "Gemma 4 26B-A4B": "gemma4:26b",
    "Mistral Small 3.2 24B": "mistral-small3.2:24b",
    "IBM Granite 4.1 30B": "granite4.1:30b",
}


def controles(cartes, disque, ram, bases, autorises, imposees=None):
    choix, refus = {}, {}
    for k, m in CAT.items():
        if m.type_hf == "qwen4_moe":
            continue
        motifs = []
        if k not in bases:
            motifs.append("base absente ou incomplète")
        if k not in autorises:
            motifs.append("à valider sur cette installation")
        if ram is None or ram < m.ram * GIO:
            motifs.append(f"RAM requise · {m.ram} Gio")
        if disque < m.disque * GIO:
            motifs.append(f"disque requis · {m.disque} Gio")
        compatibles = [g for g in cartes if m.type_hf == "qwen2" or g.get("bf16", False)]
        if imposees and k in imposees:
            compatibles = [g for g in compatibles if g["index"] == imposees[k]]
        if not compatibles:
            motifs.append("aucune carte compatible" if not cartes else "calcul BF16 non vérifié")
        elif max(g["libre"] for g in compatibles) < m.vram * GIO:
            motifs.append(f"{m.vram} Gio libres requis sur une carte")
        if motifs:
            refus[k] = " · ".join(motifs)
            continue
        gpu = max(compatibles, key=lambda g: g["libre"])
        choix[k] = dict(base=k, gpu=gpu["index"], nom=gpu["nom"], seq=m.seq, rang=8, lot=1)
    return choix, refus


def profil(cartes, disque, bases):
    choix, _ = controles(cartes, disque, 10**18, bases, bases)
    return next(iter(choix.values()), None)


def chargeur(m):
    if m.type_hf in ("gemma4", "mistral3"):
        from unsloth import FastModel

        return FastModel
    if m.moteur == "Unsloth":
        from unsloth import FastLanguageModel

        return FastLanguageModel
    return None


def charger(base, cfg, api, torch):
    m = CAT[cfg["base"]]
    options = dict(device_map={"": cfg["gpu"]}, local_files_only=True, trust_remote_code=False)
    if "indices" in cfg:
        options.update(
            device_map="balanced", max_memory={i: (cfg["minimum"] - 1) * GIO for i in range(len(cfg["indices"]))}
        )
    if api is None:
        from transformers import AutoModelForCausalLM, AutoTokenizer

        modele = AutoModelForCausalLM.from_pretrained(str(base), dtype=torch.bfloat16, use_safetensors=True, **options)
        tok = AutoTokenizer.from_pretrained(str(base), local_files_only=True, trust_remote_code=False)
        return modele, tok
    ancien = m.type_hf == "qwen2"
    return api.from_pretrained(
        model_name=str(base),
        max_seq_length=cfg["seq"],
        load_in_4bit=ancien,
        load_in_16bit=not ancien,
        full_finetuning=False,
        dtype=None if ancien else torch.bfloat16,
        **options,
    )


def adapter(modele, cfg, api):
    commun = dict(r=cfg["rang"], lora_alpha=cfg.get("alpha", 16), lora_dropout=0, bias="none")
    if api is None:
        from peft import get_peft_model, LoraConfig

        modele.config.use_cache = False
        modele.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        return get_peft_model(
            modele, LoraConfig(task_type="CAUSAL_LM", target_modules=["q_proj", "k_proj", "v_proj", "o_proj"], **commun)
        )
    if CAT[cfg["base"]].type_hf in ("gemma4", "mistral3"):
        commun.update(
            finetune_vision_layers=False,
            finetune_language_layers=True,
            finetune_attention_modules=True,
            finetune_mlp_modules=True,
        )
    else:
        commun.update(target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"])
    return api.get_peft_model(modele, **commun, use_gradient_checkpointing="unsloth", random_state=3407)


def patienter(geste, delai=8.0):
    """Sous Windows, un fichier lu par AxiorHub au même instant refuse d'être remplacé (« Accès refusé »). Vu le 23 décembre 2026 : la page
    d'avancement interrompait tout l'entraînement. On réessaie pendant quelques secondes ; au-delà, l'erreur est dite."""
    fin = time.monotonic() + delai
    while True:
        try:
            return geste()
        except PermissionError:
            if time.monotonic() > fin:
                raise
            time.sleep(0.05)


def lire(p):
    return json.loads(patienter(p.read_bytes, 2.0))


def ecrire(p, obj):
    tmp = p.with_suffix(".tmp")
    patienter(lambda: tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf8"))
    patienter(lambda: os.replace(tmp, p))


def empreinte_base(base):
    import hashlib

    h = hashlib.sha256()
    for f in sorted(base.iterdir()):
        if f.is_file() and f.suffix in (".safetensors", ".json", ".model", ".jinja", ".txt"):
            h.update(f.name.encode())
            h.update(f.stat().st_size.to_bytes(8, "big"))
            with f.open("rb") as flux:
                for bloc in iter(lambda: flux.read(4 * 1024 * 1024), b""):
                    h.update(bloc)
    return h.hexdigest()


def versions_calcul(torch):
    from importlib.metadata import version, PackageNotFoundError

    versions = {"rocm": torch.version.hip, "cuda": torch.version.cuda}
    for paquet in ("torch", "transformers", "peft", "accelerate", "deepspeed", "safetensors", "unsloth"):
        try:
            versions[paquet] = version(paquet)
        except PackageNotFoundError:
            versions[paquet] = None
    return versions


def sonde_carte(index):
    """Une seule carte, seule visible de ce processus : VRAM libre et petite opération effective. Vide : carte inutilisable."""
    # La sonde de calcul est commune à PEFT et Unsloth.
    # Le moteur complet est validé séparément, par l'essai fictif ou par l'installateur.
    import torch

    from transformers import Trainer  # noqa: F401

    if torch.cuda.device_count() != 1:
        return []
    fiche = torch.cuda.get_device_properties(0)
    if getattr(fiche, "is_integrated", 0):  # puce intégrée au processeur : sa « VRAM » est la mémoire vive de l'ordinateur
        return []
    versions = versions_calcul(torch)
    try:
        t = torch.ones((16, 16), device="cuda", dtype=torch.float16)
        if (t @ t).sum().item() != 4096:
            return []
        bf16 = False
        try:
            if torch.cuda.is_bf16_supported():
                b = t.bfloat16()
                bf16 = (b @ b).float().sum().item() == 4096
        except (RuntimeError, TypeError):
            pass
        libre, total = torch.cuda.mem_get_info()
    except RuntimeError:
        return []
    return [
        dict(
            index=index,
            versions=versions,
            zero=bool(versions["deepspeed"] and versions["peft"] and versions["accelerate"]),
            identite=str(getattr(fiche, "uuid", "")),
            bf16=bf16,
            nom=torch.cuda.get_device_name(0),
            libre=int(libre),
            total=int(total),
            pile="ROCm" if torch.version.hip else "CUDA",
        )
    ]


def sonde():
    """Chaque carte dans son propre processus : avec deux puces AMD visibles (intégrée et dédiée), un calcul peut arrêter tout le programme
    (constaté le 23 décembre 2026 sous Windows). Une carte qui échoue n'empêche pas de voir les autres."""
    import torch

    n = torch.cuda.device_count()
    var = "HIP_VISIBLE_DEVICES" if torch.version.hip else "CUDA_VISIBLE_DEVICES"
    valeur = os.environ.get(var) or os.environ.get("CUDA_VISIBLE_DEVICES", "")
    table = valeur.split(",") if valeur else [str(i) for i in range(n)]

    def une(i):
        env = dict(os.environ, **{var: table[i], "CUDA_VISIBLE_DEVICES": table[i]})
        try:
            r = subprocess.run(
                [sys.executable, "-I", str(Path(__file__).resolve()), "sonde-carte", str(i)],
                env=env,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=80,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return json.loads(r.stdout.rsplit(b"AXH129=", 1)[1].splitlines()[0])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            return []

    from concurrent.futures import ThreadPoolExecutor

    nombre = min(n, len(table))
    with ThreadPoolExecutor(max(1, min(4, nombre))) as pool:
        return [g for lot in pool.map(une, range(nombre)) for g in lot]


def rythme(instants, accumulation=1):
    """Durée d'un exemple, en secondes : médiane des pas de la seconde moitié. Les premiers pas préparent la carte et durent bien plus longtemps."""
    paires = list(zip(instants, instants[1:]))
    ecarts = sorted(b - a for a, b in paires[len(paires) // 2 :])
    return round(ecarts[len(ecarts) // 2] / max(1, accumulation), 3) if ecarts else 0


class Arret(Exception):
    pass


def halte(d):
    if (d / "arreter").exists():
        raise Arret()


def exemple(tok, messages, taille, type_hf=None):
    def encoder(msg, prompt):
        options = {"enable_thinking": False} if type_hf in ("qwen3_5", "qwen4_moe", "gemma4") else {}
        texte = tok.apply_chat_template(msg, tokenize=False, add_generation_prompt=prompt, **options)
        return tok(texte, add_special_tokens=False)["input_ids"]

    question = encoder(messages[:-1], True)  # tout sauf la réponse : une consigne peut précéder la demande
    complet = encoder(messages, False)
    if complet[: len(question)] != question or len(complet) <= len(question) or len(complet) > taille:
        return None
    return {
        "input_ids": complet,
        "attention_mask": [1] * len(complet),
        "labels": [-100] * len(question) + complet[len(question) :],
    }


def repartition(modele, cfg):
    if "indices" not in cfg:
        return
    attendu = set(range(len(cfg["indices"])))
    carte = getattr(modele, "hf_device_map", {}) or {}
    valeurs = {str(v).removeprefix("cuda:") for v in carte.values()}
    if valeurs != {str(i) for i in attendu}:
        raise RuntimeError("repartition")
    # Refus des poids de calcul restés sur CPU, disque ou une seule carte.
    places = {p.device.index if p.device.type == "cuda" else None for p in modele.parameters()}
    if places != attendu:
        raise RuntimeError("repartition")


def apprendre(d, base, cfg, etat):
    m = CAT[cfg["base"]]
    api = chargeur(m)
    import torch
    from transformers import Trainer, TrainerCallback, TrainingArguments, default_data_collator

    if not torch.cuda.is_available():
        raise RuntimeError("gpu")
    n = len(cfg.get("indices", [0]))
    if torch.cuda.device_count() != n:
        raise RuntimeError("gpu")
    for i in range(n):
        torch.cuda.set_device(i)
        libre, _ = torch.cuda.mem_get_info()
        if libre < cfg.get("minimum", m.vram) * GIO:
            raise RuntimeError("vram")
        if m.type_hf != "qwen2" and not torch.cuda.is_bf16_supported():
            raise RuntimeError("gpu")
    torch.cuda.set_device(0)
    etat("chargement")
    torch.manual_seed(3407)
    modele, processor = charger(base, cfg, api, torch)
    repartition(modele, cfg)
    tok = getattr(processor, "tokenizer", processor)
    if not getattr(tok, "chat_template", None) and getattr(processor, "chat_template", None):
        tok.chat_template = processor.chat_template
    halte(d)
    jeux, ecartes = {}, 0
    for part in ("train", "test"):
        lignes = [
            json.loads(line)["messages"] for line in (d / (part + ".jsonl")).read_bytes().splitlines() if line.strip()
        ]
        jeux[part] = [x for row in lignes if (x := exemple(tok, row, cfg["seq"], m.type_hf)) is not None]
        if (len(jeux[part]) != len(lignes) and not cfg.get("ecarter_longs")) or not jeux[part]:
            raise ValueError("longueur")
        if cfg.get("jeu_revu") and len(jeux[part]) != len(lignes):
            raise ValueError("longueur")
        ecartes += len(lignes) - len(jeux[part]) if part == "train" else 0
    modele = adapter(modele, cfg, api)
    if "indices" in cfg:
        modele.is_parallelizable = True
        modele.model_parallel = True

    import time

    instants = []

    class Suivi(TrainerCallback):
        def on_step_end(self, args, state, control, **kwargs):
            halte(d)
            instants.append(time.monotonic())
            etat("entrainement", pas=state.global_step, total=state.max_steps)

        def on_prediction_step(self, args, state, control, **kwargs):
            halte(d)

    bf = torch.cuda.is_bf16_supported()
    args = TrainingArguments(
        output_dir=str(d / "travail"),
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=int(cfg.get("accumulation", 4)),
        num_train_epochs=int(cfg.get("passes", 1)),
        learning_rate=float(cfg.get("taux", 1e-4)),
        bf16=bf,
        fp16=not bf,
        seed=3407,
        report_to="none",
        save_strategy="no",
        logging_strategy="no",
        disable_tqdm=True,
        prediction_loss_only=True,
        remove_unused_columns=False,
        dataloader_num_workers=0,
    )
    trainer = Trainer(
        model=modele,
        args=args,
        train_dataset=jeux["train"],
        eval_dataset=jeux["test"],
        data_collator=default_data_collator,
        callbacks=[Suivi()],
    )
    etat("evaluation")
    avant = float(trainer.evaluate()["eval_loss"])
    halte(d)
    torch.cuda.synchronize()
    depart = time.monotonic()
    trainer.train()
    torch.cuda.synchronize()
    secondes = time.monotonic() - depart
    halte(d)
    apres = float(trainer.evaluate()["eval_loss"])
    if not all(math.isfinite(x) for x in (avant, apres)):
        raise ValueError("score")
    halte(d)
    dest = d / "adaptateur"
    modele.save_pretrained(str(dest), safe_serialization=True)
    archiver(d, cfg, m, processor)
    return dict(
        avant=avant,
        apres=apres,
        secondes=secondes,
        par_exemple=rythme(instants, int(cfg.get("accumulation", 4))),
        pics=[torch.cuda.max_memory_allocated(i) for i in range(n)],
        exemples=len(jeux["train"]),
        ecartes=ecartes,
    )


def archiver(d, cfg, m, processor):
    dest = d / "adaptateur"
    processor.save_pretrained(str(dest))
    if not (dest / "adapter_model.safetensors").is_file():
        raise RuntimeError("adaptateur")
    # La copie portable ne divulgue pas le chemin de base sur le serveur.
    ac = lire(dest / "adapter_config.json")
    ac["base_model_name_or_path"] = m.depot
    ecrire(dest / "adapter_config.json", ac)
    ecrire(
        dest / "axiorhub.json",
        {
            "depot": m.depot,
            "empreinte_base": cfg["empreinte_base"],
            "methode": m.precision,
            "moteur": "DeepSpeed/PEFT" if cfg.get("deport") else m.moteur,
        },
    )
    with zipfile.ZipFile(d / "adaptateur.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in dest.iterdir():
            if f.suffix in (".safetensors", ".json", ".txt", ".model", ".jinja") and f.is_file() and not f.is_symlink():
                if f.name == "tokenizer_config.json":
                    tc = lire(f)
                    tc.pop("name_or_path", None)
                    z.writestr(f.name, json.dumps(tc, ensure_ascii=False))
                else:
                    z.write(f, f.name)


def commande(d, *args):
    halte(d)
    subprocess.run(
        list(map(str, args)),
        cwd=d,
        check=True,
        timeout=3600,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    halte(d)


def quantifieur(outil):
    """``llama-quantize`` à la racine de llama.cpp, ou à l'endroit où l'installe Unsloth (``build/bin``)."""
    nom = "llama-quantize.exe" if os.name == "nt" else "llama-quantize"
    for rel in ("", "build/bin/Release", "build/bin"):
        p = Path(outil) / rel / nom
        if p.is_file():
            return p
    return None


def convertir(d, base, cfg, etat):
    """Réouvrir la base, la fusionner avec l'adaptateur sans téléchargement, puis produire ``cabinet.gguf`` (Ollama et Unsloth Studio)."""
    import gc

    from transformers import AutoModelForCausalLM, AutoTokenizer
    from peft import PeftModel

    etat("fusion")
    if CAT[cfg["base"]].type_hf in ("qwen3_5", "gemma4", "mistral3"):
        from transformers import AutoModelForImageTextToText as Classe, AutoProcessor as Tokeniseur
    else:
        Classe, Tokeniseur = AutoModelForCausalLM, AutoTokenizer
    model = Classe.from_pretrained(
        str(base),
        local_files_only=True,
        trust_remote_code=False,
        torch_dtype="auto",  # précision du fichier : les poids restent lus sur le disque, sans copie complète en mémoire vive
        device_map={"": "cpu"},
        use_safetensors=True,
    )
    model = PeftModel.from_pretrained(model, str(d / "adaptateur"), local_files_only=True).merge_and_unload(
        safe_merge=True
    )
    sortie = d / "fusion"
    model.save_pretrained(str(sortie), safe_serialization=True, max_shard_size="2GB")
    Tokeniseur.from_pretrained(str(base), local_files_only=True, trust_remote_code=False).save_pretrained(str(sortie))
    del model
    gc.collect()  # sinon la mémoire du modèle reste prise pendant toute la conversion
    halte(d)
    etat("conversion")
    outil = Path(os.environ["AXH_LLAMA_CPP"])
    # Un arrêt du quantifieur ne doit jamais laisser un fichier publiable.
    gguf = d / "cabinet.part.gguf"
    gguf.unlink(missing_ok=True)

    def appel(*args):
        commande(d, *args)

    appel(sys.executable, outil / "convert_hf_to_gguf.py", sortie, "--outfile", d / "f16.gguf", "--outtype", "f16")
    appel(quantifieur(outil), d / "f16.gguf", gguf, "Q4_K_M")
    with gguf.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError("gguf")
    halte(d)
    os.replace(gguf, d / "cabinet.gguf")
    # Copies de travail de cette étape : plusieurs dizaines de Gio que rien ne relit ensuite.
    shutil.rmtree(sortie, ignore_errors=True)
    (d / "f16.gguf").unlink(missing_ok=True)
    return dict(gguf=True)


def _api(route, corps=None, delai=300):
    """Ollama des réglages (``OLLAMA_HOST``), sans proxy : une question fictive, jamais un texte du jeu."""
    import urllib.request

    demande = urllib.request.Request(
        os.environ["OLLAMA_HOST"].rstrip("/") + route,
        json.dumps(corps).encode() if corps else None,
        {"Content-Type": "application/json"},
    )
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(demande, timeout=delai) as r:
        return json.load(r)


def _version_ollama():
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.|$)", str(_api("/api/version", delai=20).get("version") or ""))
    return (int(m[1]), int(m[2])) if m else (0, 0)


def ollama(d, base, cfg, etat):
    """Import, puis une vraie réponse : l'IA n'est annoncée prête que si Ollama sait s'en servir."""
    if not (d / "cabinet.gguf").is_file():
        convertir(d, base, cfg, etat)
    os.environ.setdefault("OLLAMA_HOST", "http://127.0.0.1:11434")
    etat("import")
    format_dialogue = FORMATS_OLLAMA.get(CAT[cfg["base"]].type_hf)
    if format_dialogue and _version_ollama() < format_dialogue[0]:
        return dict(gguf=True, code="ollama_ancien130")
    lignes = ["FROM ./cabinet.gguf"]
    if format_dialogue:
        lignes += ["RENDERER " + format_dialogue[1], "PARSER " + format_dialogue[1]]
    (d / "Modelfile").write_text("\n".join([*lignes, "PARAMETER temperature 0", ""]), encoding="utf8")
    nom = "axh-cabinet-" + d.name
    cree = valide = False
    try:
        commande(d, os.environ["AXH_OLLAMA"], "create", nom, "-f", d / "Modelfile")
        cree = True
        question = dict(model=nom, stream=False, think=False, messages=[{"role": "user", "content": "Bonjour"}], options=dict(num_predict=32))
        rep = _api("/api/chat", question)
        if not isinstance(rep, dict) or rep.get("error") or rep.get("done") is False:
            raise ValueError("incomplet")
        msg = rep.get("message")
        if not isinstance(msg, dict) or not isinstance(msg.get("content"), str) or not msg["content"].strip():
            raise ValueError("vide")
        valide = True
    except (OSError, ValueError, subprocess.SubprocessError):
        return dict(gguf=True, code="ollama_refus130")
    finally:
        if not valide:
            (d / "Modelfile").unlink(missing_ok=True)
            if cree:
                try:
                    commande(d, os.environ["AXH_OLLAMA"], "rm", nom)
                except (OSError, subprocess.SubprocessError):
                    ecrire(d / "nettoyage130.json", {"modele": nom})
    (d / "nettoyage130.json").unlink(missing_ok=True)
    return dict(modele=nom, gguf=True)


def rester_eveille():
    """Windows : pas de mise en veille tant que ce calcul tourne (l'écran peut s'éteindre). Le réglage cesse avec le processus."""
    if os.name == "nt":
        import ctypes

        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def run(d, mode, base):
    import time

    rester_eveille()

    p = d / "etat.json"

    def etat(phase, **infos):
        ecrire(p, dict(phase=phase, instant=time.time(), mode=mode, **infos))

    try:
        halte(d)
        cfg = lire(d / "profil.json")
        if mode == "entrainer" and "fin" in cfg:
            # La limite reste appliquée même après disparition du superviseur.
            import threading

            def limite():
                restant = cfg["fin"] - time.time()
                if restant > 0:
                    time.sleep(restant)
                (d / "arreter").touch()
                time.sleep(10)
                os._exit(2)

            if time.time() >= cfg["fin"]:
                raise Arret()
            threading.Thread(target=limite, daemon=True).start()
        if "empreinte_base" in cfg and cfg["empreinte_base"] != empreinte_base(base):
            raise ValueError("base")
        if mode == "entrainer":
            if "empreinte_base" not in cfg:
                cfg["empreinte_base"] = empreinte_base(base)
                ecrire(d / "profil.json", cfg)
            halte(d)
            if cfg.get("deport"):
                import importlib.util

                spec = importlib.util.spec_from_file_location("zero130", Path(__file__).with_name("zero130.py"))
                zero = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(zero)
                result = zero.lancer(d, base, cfg, sys.modules[__name__], etat)
            else:
                if cfg["base"] == "q4-35":
                    raise RuntimeError("profil")
                result = apprendre(d, base, cfg, etat)
            halte(d)
            ecrire(d / "scores.json", result)
        elif mode == "ollama":
            result = ollama(d, base, cfg, etat)
        elif mode == "convertir":
            result = convertir(d, base, cfg, etat)
        else:
            raise ValueError("mode")
        halte(d)
        etat("termine", **result)
    except Arret:
        etat("annule")
    except Exception as ex:
        # Ne pas journaliser de texte du jeu, de chemin ou de jeton.
        code = (
            str(ex)
            if str(ex)
            in (
                "longueur",
                "vram",
                "gpu",
                "score",
                "base",
                "repartition",
                "zero3",
                "parametre",
                "tampon",
                "longueur",
                "experts",
                "partition",
                "cibles",
                "adaptateur",
                "entete",
            )
            else type(ex).__name__
        )
        etat("echec", code=code)
        return 1
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1] == "sonde":
        print("AXH129=" + json.dumps(sonde()))
    elif sys.argv[1] == "sonde-carte":
        print("AXH129=" + json.dumps(sonde_carte(int(sys.argv[2]))))
    else:
        sys.exit(run(Path(sys.argv[2]), sys.argv[1], Path(sys.argv[3])))

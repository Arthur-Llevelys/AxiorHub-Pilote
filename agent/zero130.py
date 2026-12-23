"""Moteur expérimental ZeRO-3. Ce fichier est lancé par le Python de calcul sous Linux."""

import json
import os
from pathlib import Path
import math
import signal
import subprocess
import sys
import tempfile
import time


def taille_max(base):
    """Plus grand tenseur des fichiers de poids, en éléments. Aucune allocation des poids."""
    maximum = 0
    for f in base.glob("model*.safetensors"):
        with f.open("rb") as flux:
            n = int.from_bytes(flux.read(8), "little")
            if not 0 < n <= 32 * 1024**2:
                raise ValueError("entete")
            meta = json.loads(flux.read(n))
        for nom, info in meta.items():
            if nom != "__metadata__":
                maximum = max(maximum, math.prod(info["shape"]))
    if not maximum:
        raise ValueError("entete")
    return maximum


def configuration(cfg, nvme):
    stockage = {"device": "cpu", "pin_memory": False}
    if cfg["deport"] == "nvme":
        stockage.update(
            device="nvme",
            nvme_path=str(nvme),
            max_in_cpu=250_000_000,
            buffer_count=5,
            buffer_size=cfg.get("tampon", 100_000_000),
        )
    elif cfg["deport"] != "cpu":
        raise ValueError("deport")
    return {
        "train_micro_batch_size_per_gpu": 1,
        "gradient_accumulation_steps": 1,
        "bf16": {"enabled": True},
        "optimizer": {"type": "AdamW", "params": {"lr": 0.0001, "weight_decay": 0.0}},
        "gradient_clipping": 1.0,
        "zero_optimization": {
            "stage": 3,
            "offload_param": stockage,
            "offload_optimizer": {"device": "cpu", "pin_memory": False},
            "overlap_comm": False,
            "reduce_bucket_size": 8_000_000,
            "stage3_prefetch_bucket_size": 8_000_000,
            "stage3_param_persistence_threshold": 10000,
            "stage3_max_live_parameters": 100_000_000,
            "stage3_max_reuse_distance": 100_000_000,
        },
    }


def commande(d, base, cfg, swap):
    return [
        sys.executable,
        "-I",
        "-m",
        "torch.distributed.run",
        "--nnodes=1",
        "--rdzv-backend=c10d",
        "--rdzv-endpoint=127.0.0.1:0",
        "--max-restarts=0",
        "--nproc-per-node=" + str(len(cfg["indices"])),
        str(Path(__file__).resolve()),
        str(d),
        str(base),
        str(swap),
    ]


def lancer(d, base, cfg, K, etat):
    if sys.platform != "linux" or not cfg.get("indices"):
        raise RuntimeError("gpu")
    # Les enfants héritent du groupe du parent. Sur arrêt externe, le superviseur ferme le groupe.
    etat("chargement")
    env = dict(
        os.environ,
        PYTHONSAFEPATH="1",
        PYTHONNOUSERSITE="1",
        NCCL_SOCKET_IFNAME="lo",
        GLOO_SOCKET_IFNAME="lo",
        OMP_NUM_THREADS="1",
    )
    with tempfile.TemporaryDirectory(dir=d, prefix="zero-") as swap:
        p = subprocess.Popen(commande(d, base, cfg, swap), env=env, cwd=d, stdin=subprocess.DEVNULL)
        try:
            while p.poll() is None:
                if time.time() >= cfg["fin"]:
                    (d / "arreter").touch()
                K.halte(d)
                time.sleep(0.5)
        finally:
            if p.poll() is None:
                p.send_signal(signal.SIGTERM)
                try:
                    p.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
        K.halte(d)
        if p.returncode != 0:
            for f in d.glob("erreur-*.json"):
                raise RuntimeError(K.lire(f)["code"])
            raise RuntimeError("zero3")
    result = K.lire(d / "mesure130.json")
    if not (d / "adaptateur.zip").is_file() or not all(math.isfinite(result[x]) for x in ("avant", "apres")):
        raise RuntimeError("score")
    return result


def rang(d, base, swap, K):
    import torch
    import torch.distributed as dist
    import deepspeed
    from transformers import AutoTokenizer, AutoModelForCausalLM
    from transformers.integrations import HfDeepSpeedConfig
    from peft import get_peft_model, LoraConfig
    from safetensors.torch import load_file

    cfg = K.lire(d / "profil.json")
    m = K.CAT[cfg["base"]]
    i = int(os.environ["LOCAL_RANK"])
    torch.cuda.set_device(i)
    deepspeed.init_distributed(dist_backend="nccl", auto_mpi_discovery=False)
    n = dist.get_world_size()
    if (
        n != len(cfg["indices"])
        or not torch.cuda.is_bf16_supported()
        or torch.cuda.mem_get_info()[0] < cfg["minimum"] * K.GIO
    ):
        raise RuntimeError("gpu")
    torch.manual_seed(3407)
    # ZeRO-3 doit encore pouvoir reconstituer les paramètres actifs sur chaque carte.
    maximum = taille_max(base)
    if maximum * 2 + 2 * K.GIO > torch.cuda.mem_get_info()[0]:
        raise RuntimeError("parametre")
    if cfg["deport"] == "nvme":
        tampon = max(100_000_000, math.ceil(maximum / (n * 4096)) * 4096)
        if tampon * 2 * 5 * n > 16 * K.GIO:
            raise RuntimeError("tampon")
        cfg["tampon"] = tampon
    spec = configuration(cfg, swap)
    # Conserver une référence vivante pendant le chargement partitionné.
    hf = HfDeepSpeedConfig(spec)
    if not hf.is_zero3():
        raise RuntimeError("zero3")
    cls = AutoModelForCausalLM
    if m.type_hf == "qwen4_moe":
        from transformers import AutoModelForMultimodalLM as cls
    if m.type_hf == "qwen3_5":
        from transformers import AutoModelForImageTextToText as cls
    local = dict(local_files_only=True, trust_remote_code=False)
    tok = AutoTokenizer.from_pretrained(str(base), **local)
    model = cls.from_pretrained(str(base), dtype=torch.bfloat16, use_safetensors=True, **local)
    if model.config.model_type != m.type_hf or not any(hasattr(x, "ds_id") for x in model.parameters()):
        raise RuntimeError("partition")
    model.config.use_cache = False
    cibles = [
        name
        for name, _ in model.named_modules()
        if name.endswith((".q_proj", ".v_proj"))
        and not any(x in name.lower() for x in ("vision", "visual", "audio", "projector"))
    ]
    if not cibles:
        raise RuntimeError("cibles")
    model = get_peft_model(
        model, LoraConfig(task_type="CAUSAL_LM", r=cfg["rang"], lora_alpha=16, target_modules=cibles, bias="none")
    )
    if m.type_hf == "qwen4_moe" and n > 1:
        from deepspeed.utils import set_z3_leaf_modules

        classes = {type(mod) for mod in model.modules() if hasattr(mod, "experts") and hasattr(mod, "gate")}
        if not classes:
            raise RuntimeError("experts")
        set_z3_leaf_modules(model, list(classes))
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    params = {k: p for k, p in model.named_parameters() if p.requires_grad}
    if not params or not all("lora_" in k for k in params):
        raise RuntimeError("lora")
    engine, _, _, _ = deepspeed.initialize(model=model, model_parameters=list(params.values()), config=spec)
    if engine.zero_optimization_stage() != 3:
        raise RuntimeError("partition")

    def lignes(part):
        rows = []
        for line in (d / (part + ".jsonl")).read_bytes().splitlines():
            x = K.exemple(tok, json.loads(line)["messages"], cfg["seq"], m.type_hf)
            if x is None:
                raise ValueError("longueur")
            rows.append(x)
        if not rows:
            raise ValueError("vide")
        return rows

    train, test = lignes("train"), lignes("test")

    def passe(rows, apprendre):
        engine.train(apprendre)
        somme = torch.zeros(2, dtype=torch.float32, device=engine.device)
        for debut in range(0, len(rows), n):
            K.halte(d)
            idx = debut + i
            row = rows[idx % len(rows)]
            tensors = {k: torch.tensor([v], device=engine.device) for k, v in row.items()}
            with torch.set_grad_enabled(apprendre):
                loss = engine(**tensors, use_cache=False).loss
            if idx < len(rows):
                somme[0] += loss.detach().float()
                somme[1] += 1
            if apprendre:
                engine.backward(loss * (n / min(n, len(rows) - debut) if idx < len(rows) else 0.0))
                engine.step()
                if i == 0:
                    K.ecrire(
                        d / "etat.json", dict(phase="entrainement", pas=min(debut + n, len(rows)), total=len(rows))
                    )
        dist.all_reduce(somme)
        return (somme[0] / somme[1]).item()

    avant = passe(test, False)
    torch.cuda.synchronize()
    depart = time.monotonic()
    perte = passe(train, True)
    torch.cuda.synchronize()
    duree = time.monotonic() - depart
    apres = passe(test, False)
    if not all(math.isfinite(x) for x in (avant, apres, perte)):
        raise ValueError("score")
    pics = [None] * n
    dist.all_gather_object(pics, torch.cuda.max_memory_allocated(i))
    K.halte(d)
    lora = {}
    for name, p in params.items():
        with deepspeed.zero.GatheredParameters([p], enabled=hasattr(p, "ds_id")):
            if i == 0:
                lora[name] = p.detach().cpu().clone()
    if i == 0:
        dest = d / "adaptateur"
        model.save_pretrained(str(dest), state_dict=lora, safe_serialization=True, save_embedding_layers=False)
        valeurs = load_file(str(dest / "adapter_model.safetensors"))
        if (
            not valeurs
            or not all(t.numel() > 0 and torch.isfinite(t).all().item() for t in valeurs.values())
            or not any("lora_B" in k and torch.count_nonzero(t).item() for k, t in valeurs.items())
        ):
            raise ValueError("adaptateur")
        K.archiver(d, cfg, m, tok)
        K.ecrire(d / "mesure130.json", dict(avant=avant, apres=apres, secondes=duree, pics=pics, exemples=len(train)))
    dist.barrier()
    dist.destroy_process_group()


if __name__ == "__main__":
    os.umask(0o077)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import calcul129 as K

    try:
        rang(*(Path(x) for x in sys.argv[-3:]), K)
    except Exception as exc:
        code = str(exc)
        if code in ("parametre", "tampon", "longueur", "experts", "partition", "gpu", "cibles", "adaptateur", "entete"):
            K.ecrire(
                Path(sys.argv[-3]) / ("erreur-" + str(int(os.getenv("LOCAL_RANK", "0"))) + ".json"), dict(code=code)
            )
        raise

"""5.6.130 : « Mon IA entraînée sur mes données », le parcours simple en cinq étapes.

Demandes de l'avocat du 23 décembre 2026 : l'IA apprend le FOND des dossiers (pas seulement un style), avec les VRAIES données (elle ne quitte
pas le cabinet), par des boutons compréhensibles sans connaissance technique. L'atelier détaillé (``atelier129``) reste derrière « Réglages
avancés » et fournit le calcul, le verrou, la programmation de nuit et les exports.

1. Préparer mon ordinateur (``equipement130``)  2. Choisir les dossiers  3. Relire ce qui sera appris, écrit par écrit
4. Entraîner cette nuit ou maintenant ; la conversion s'enchaîne seule  5. Essayer, puis utiliser dans AxiorHub ; retour en arrière d'un clic.

Mesure du 23 décembre 2026 sur une vraie carte de 16 Go (douze dossiers fictifs, Qwen3.5 4B, réglages ``calcul129.DOSSIERS``). Répéter les
mêmes exemples ne suffit pas : un fait n'est retrouvé que s'il a été demandé sous plusieurs tournures et sous chaque nom du dossier, avec une
réponse qui nomme le dossier et le résume (``dossiers130``). Deux passages donnent alors 22 bonnes réponses sur 24 questions neuves, sans
mélange de dossiers ; davantage de passages multiplie les refus à tort. Seule avec ses dossiers, l'IA oublie ses tâches courantes et y glisse des
faits appris (2 réussies sur 8) : des exercices fictifs sont ajoutés (``courant130``), 6 sur 8, et les dossiers inconnus sont mieux reconnus."""

from hashlib import sha256
import json
import os
import re
import secrets
import shutil
import unicodedata

from . import calcul129 as K, corpus129 as C, courant130 as T, dossiers130 as D, entrainement56119 as E, equipement130 as Q, lecture131 as L
from .common import HTTP, Stop, private_json

TITRE = "Mon IA entraînée sur mes données"
ACTIONS = {"equiper", "rassembler", "constituer"}
PASSES = 2
DOSSIERS_MAX = 20
TEMOINS = 16
SOURCES = ["dossiers", "courriels", "regles"]
ROLE = "complexe"
FICHES = {"parties", "faits", "decisions"}
MSG = {
    "base130": "Modèle absent du répertoire configuré. Vérifiez le chemin des modèles.",
    "convertisseur130": "La conversion est indisponible. Vérifiez llama.cpp avant de continuer.",
    "doute130": "Nommez un seul dossier appris avec son intitulé complet.",
    "valider130": "Comparez une réponse avec son exemple réservé avant activation.",
    "longueur": "Un exemple dépasse la taille admise ou son format est incompatible. Réduisez la sélection.",
    "nettoyage130": "Vérifiez dans Ollama si le modèle partiellement importé doit être supprimé.",
    "serveur130": "Sur le serveur, l’entraînement se prépare avec l’installateur : ouvrez les réglages avancés.",
    "carte130": "Aucune carte graphique compatible n’a été trouvée. Il faut une carte NVIDIA ou AMD récente, sous Windows ou Linux.",
    "vram_total130": "La carte graphique n’a pas assez de mémoire : il en faut au moins 8 Go, et 12 Go pour un meilleur résultat.",
    "vram130": "La mémoire de la carte graphique est occupée. Fermez les autres logiciels d’IA et les jeux, puis recommencez.",
    "ram": "Il n’y a pas assez de mémoire vive libre pour préparer votre IA : il en faut jusqu’à 20 Go. Fermez les autres logiciels, puis recommencez.",
    "espace130": "Il manque de la place sur le disque : prévoyez environ 60 Go libres, puis recommencez.",
    "installation130": "Le logiciel de calcul n’a pas pu être installé. Vérifiez la connexion à internet, puis recommencez.",
    "essai130": "L’essai avec des exemples fictifs a échoué. Mettez à jour le pilote de la carte graphique, redémarrez, puis recommencez.",
    "interrompu130": "Le calcul s’est arrêté avant la fin. Fermez les autres logiciels, puis recommencez.",
    "pas_pret130": "Préparez d’abord l’ordinateur (étape 1).",
    "aucun130": "Cochez au moins un dossier.",
    "trop130": "Choisissez au plus vingt dossiers pour un même entraînement.",
    "peu130": "Il n’y a pas assez à apprendre dans ces dossiers : il faut au moins dix passages. Ajoutez un dossier.",
    "limite_dossiers": "Il y a trop de textes pour une seule nuit. Choisissez moins de dossiers.",
    "question130": "Écrivez une question.",
    "reponse130": "L’IA n’a pas répondu. Vérifiez qu’Ollama est ouvert, puis recommencez.",
    "ollama_ancien130": "Votre IA est prête, mais votre Ollama est trop ancien pour elle. Mettez Ollama à jour (version 0.30 ou plus récente), puis cliquez sur « Terminer la préparation ».",
    "ollama_distant130": "Votre IA contient des données de clients : elle ne peut pas être envoyée à un Ollama situé hors du cabinet.",
    "ollama_refus130": "Votre IA est prête, mais Ollama n’a pas réussi à l’ouvrir. Mettez Ollama à jour, ou téléchargez votre IA pour l’ouvrir dans Unsloth Studio.",
    "ollama130": "Ollama n’est pas installé sur cet ordinateur : téléchargez le fichier de votre IA pour l’ouvrir dans Unsloth Studio.",
    "telechargement_local_strict": "Le mode local strict interdit ce téléchargement. L’administrateur peut l’admettre au registre des prestataires.",
    "telechargement_moteur_local_strict": "Le mode local strict interdit ce téléchargement. L’administrateur peut l’admettre au registre des prestataires.",
}

# arrêts du calcul constatés sur une vraie carte : mémoire de la carte, mémoire vive, processus disparu (mesuré : la mémoire a manqué)
ARRETS = {"longueur": "longueur", "vram": "vram130", "OutOfMemoryError": "vram130", "MemoryError": "ram", "Processus interrompu": "interrompu130"}


def message(code):
    from .atelier129 import MSG as TECHNIQUES

    code = str(code).split(":")[0]
    code = ARRETS.get(code, code)
    if code in MSG or code in TECHNIQUES:
        return MSG.get(code) or TECHNIQUES[code]
    from .web440 import human  # pause de l'IA, politique des données : les messages communs d'AxiorHub

    commun = human(code)
    return TECHNIQUES["illisible"] if commun in (code, code.replace("_", " ")) else commun


# ---------------------------------------------------------------------------------------------- jeu d'apprentissage
def rassembler(desk, ids):
    """(corpus, écartés, groupes) ; un groupe est un écrit, une fiche de faits ou les courriels d'un dossier."""
    ids = sorted(set(ids))
    if not ids:
        raise Stop("aucun130")
    if len(ids) > DOSSIERS_MAX:
        raise Stop("trop130")
    provenances = {}
    corpus, exclus = C.fabrique(desk, SOURCES, ids, masquer=False, provenances=provenances, simple=True)
    groupes = {}
    for cle, (dossier, source, nom) in provenances.items():
        g = sha256(("%s\0%s" % (dossier, source)).encode()).hexdigest()[:16]
        groupes.setdefault(g, dict(dossier=dossier, source=source, nom=nom, cles=[]))["cles"].append(cle)
    return corpus, exclus, groupes


# Noms inventés : combinés un à un, ils apprennent à reconnaître un nom absent, pas une courte liste de noms.
PRENOMS = (
    "Ombeline", "Gaspardin", "Faustinelle", "Théodulin", "Eulaline", "Lazarin", "Rosemondine", "Firminet", "Apollinette", "Séverinot",
    "Clotairin", "Zéliane", "Barnabin", "Ysolinde", "Tancredin", "Mirabelline", "Ozanne", "Philibertin", "Quiterine", "Radegondine",
    "Sigisbertin", "Ursuline", "Valérianne", "Wandrillon", "Xavérine",
)
FAMILLES = (
    "Tressague", "Villorsec", "Mirandolle", "Carambey", "Pontestrel", "Quimperlin", "Astaville", "Doucelaur", "Verjussel", "Malacombre",
    "Bruyandet", "Fontargue", "Delmarsaque", "Roquevinel", "Santorellin", "Ostrevalin", "Kervazeau", "Lheuressin", "Marchandol", "Okonvarel",
    "Perrinolle", "Grandvaurel", "Tisserac", "Aubrelin",
)
QUESTIONS_INCONNUES = (
    "Quel est l’enjeu financier ?", "Qui est la partie adverse ?", "Quel est l’argument principal du cabinet ?", "Quelle est la date clé ?",
    "Résume les faits.", "Sur quoi porte le litige ?", "Quelle est la stratégie ?", "Combien demande-t-on ?", "Où en est le dossier ?",
    "Que dit l’expertise ?", "Qui est notre client ?", "Quelles pièces avons-nous ?", "Prépare une courte synthèse.",
)
FORMES = ("SARL", "SCI", "la société")
PART_INCONNUS = 6   # un exemple « dossier inconnu » pour six exemples de dossiers (mesuré : un pour douze laissait trop d'inventions)


def ignorances(noms, combien, posees=()):
    """Exemples qui apprennent à dire « je ne connais pas ce dossier » : noms inventés, absents des dossiers du cabinet.
    ``posees`` : les questions apprises sur les vrais dossiers. Une tournure réservée aux vrais dossiers ferait inventer (mesuré)."""
    sujets = list(dict.fromkeys([*sorted(posees), *QUESTIONS_INCONNUES]))
    connus = " ".join(noms).casefold()
    familles = [n for n in FAMILLES if n.casefold() not in connus]
    out = []
    for i in range(min(combien, len(familles) * len(PRENOMS))):
        famille = familles[i % len(familles)]
        prenom = FORMES[i // 5 % len(FORMES)] if i % 5 == 4 else PRENOMS[(i + i // len(familles)) % len(PRENOMS)]
        complet = prenom + " " + famille
        # Les mêmes tournures que pour les vrais dossiers : sinon l'IA reconnaît la tournure, pas le nom.
        q = D.questions("Dossier %s. %s" % (complet, sujets[(i + i // len(sujets)) % len(sujets)]), [complet, complet, famille])
        reponse = "Je n’ai pas appris de dossier %s. Ouvrez le dossier dans AxiorHub pour répondre avec certitude." % famille
        out.append({"messages": [{"role": "user", "content": q[(i + i // len(sujets)) % len(q)]}, {"role": "assistant", "content": reponse}]})
    return out


def _famille(groupe):
    return groupe["source"].split(":")[0]


def _corps(reponse, nom):
    """La réponse sans « Dossier X. » en tête."""
    debut = "Dossier %s. " % nom
    return reponse[len(debut):] if reponse.startswith(debut) else reponse


def retirer_ecartes(corpus, groupes, cles, ecartes, noms):
    """Demande et réponse de chaque passage gardé. Un fait ou une partie écarté quitte aussi les listes qui le répètent."""
    out = {k: [m["content"] for m in corpus[k][2]] for k in cles}
    for g in groupes.values():
        if _famille(g) not in FICHES:
            continue
        nom, retires = noms.get(g["dossier"], ""), []
        for k in ecartes.intersection(g["cles"]):
            corps = _corps(corpus[k][2][1]["content"], nom)
            if "\n" in corps:
                continue
            role, sep, qui = corps.partition(" : ")
            liste = [role + sep + x for x in qui.split(" ; ")] if _famille(g) == "parties" and sep else [corps]
            retires += [x.rstrip(". ").casefold() for x in liste]
        for k in g["cles"] if retires else ():
            if k not in out or "\n" not in out[k][1]:
                continue
            tete, *lignes = out[k][1].split("\n")
            lignes = [x for x in lignes if not any(r in x.casefold() for r in retires)]
            if lignes:
                out[k][1] = "\n".join([tete, *lignes])
            else:
                del out[k]
    return out


def reserve(textes, groupes, noms):
    """Passages gardés pour la comparaison, jamais appris : un écrit entier si possible, sinon des courriels ou d'autres textes, sinon la
    question d'un fait que les autres passages apprennent aussi. Un fait du dossier n'est donc jamais perdu."""
    cible = min(TEMOINS, max(1, len(textes) // 10))
    par_source = {}
    for g in groupes.values():
        par_source.setdefault("ecrits" if _famille(g) == "ecrit" else "fiches" if _famille(g) in FICHES else "autres", []).append(
            sorted(k for k in g["cles"] if k in textes)
        )
    ecrits = [ks for ks in par_source.get("ecrits", ()) if 0 < len(ks) <= min(TEMOINS, len(textes) // 3)]
    if ecrits:
        return set(min(ecrits, key=lambda ks: (abs(len(ks) - cible), ks)))
    autres = sorted(k for ks in par_source.get("autres", ()) for k in ks)
    if autres:
        return set(autres[: min(cible, max(1, len(autres) // 3))])
    listes = "\n".join(r for _, r in textes.values() if "\n" in r).casefold()
    sures = []
    for g in groupes.values():
        for k in g["cles"] if _famille(g) in FICHES else ():
            corps = _corps(textes[k][1], noms.get(g["dossier"], "")) if k in textes else "\n"
            if "\n" not in corps and corps.rstrip(".").casefold() in listes:
                sures.append(k)
    return set(sorted(sures or textes)[:cible])


def enrichir(textes, groupes, temoins, noms):
    """Après la mise à part des témoins : les réponses courtes d'un dossier rappellent « le dossier en bref », et la demande d'un écrit donne les
    faits utiles. Mesuré sur une vraie carte : sans ces rappels, l'IA retient nettement moins bien les dossiers."""
    courts, faits = {}, {}
    for g in groupes.values():
        if _famille(g) not in FICHES:
            continue
        for k in g["cles"]:
            corps = _corps(textes[k][1], noms.get(g["dossier"], "")) if k in textes else "\n"
            if "\n" in corps:
                continue
            courts.setdefault(g["dossier"], []).append((k, dict(sortie=textes[k][1]), corps))
            if _famille(g) == "faits" and sum(map(len, faits.get(g["dossier"], ()))) + len(corps) <= D.CONTEXTE_MAX:
                faits.setdefault(g["dossier"], []).append(corps)
    out = {k: list(v) for k, v in textes.items()}
    for liste in courts.values():
        D._rappeler([(ex, corps) for _, ex, corps in liste])
        for k, ex, _ in liste:
            if k not in temoins:
                out[k][1] = ex["sortie"]
    for g in groupes.values():
        if _famille(g) == "ecrit" and faits.get(g["dossier"]):
            for k in g["cles"]:
                if k in out:
                    out[k][0] += "\nFaits utiles :\n- " + "\n- ".join(faits[g["dossier"]])
    return out


def _lignes(dossier, reponse):
    """Empreintes des lignes d'une réponse : un ajout dans le dossier ne gêne pas, un retrait ou une correction se voit."""
    return {C.sha((dossier + "\0" + " ".join(x.split())).encode())[:24] for x in reponse.split("\n") if x.strip()}


def _par_cle(groupes):
    return {k: g["dossier"] for g in groupes.values() for k in g["cles"]}


def constituer(desk, owner, data):
    """Réserve distincte avant toute augmentation des exemples."""
    from . import atelier129 as A

    ids = sorted(set(data.get("dossier", [])))
    corpus, _, groupes = rassembler(desk, ids)
    if C.empreinte(corpus) != data.get("empreinte"):
        raise Stop("change")
    choisis = set(data.get("groupe", []))
    if not choisis or not choisis <= groupes.keys():
        raise Stop("selection")
    ecart = set(data.get("ecarter", []))
    if not ecart <= corpus.keys():
        raise Stop("selection")
    cles = sorted(k for g in choisis for k in groupes[g]["cles"] if k not in ecart)
    choisis = {g for g in choisis if set(groupes[g]["cles"]).intersection(cles)}
    if len(cles) < 10:
        raise Stop("peu130")
    if not any(groupes[g]["dossier"] for g in choisis):
        raise Stop("aucun130")
    appels = D.appellations(desk)
    noms = {mid: liste[0] for mid, liste in appels.items()}
    retenus = {g: groupes[g] for g in groupes if g in choisis}
    textes = retirer_ecartes(corpus, retenus, cles, ecart, noms)
    sources_lues = _par_cle(retenus)
    controle = sorted(set().union(*(_lignes(sources_lues[k], r) for k, (_, r) in textes.items())))
    temoins = reserve(textes, retenus, noms)
    textes = enrichir(textes, retenus, temoins, noms)

    def ligne(demande, reponse):
        return C.encode({"messages": [{"role": "user", "content": demande}, {"role": "assistant", "content": reponse}]}) + b"\n"

    cles = sorted(textes)
    lignes = [ligne(*textes[k]) for k in cles if k not in temoins]
    apprentissage = set(cles) - temoins
    autres = []
    for g in choisis:
        if groupes[g]["source"].split(":")[0] in FICHES:
            for k in groupes[g]["cles"]:
                if k not in apprentissage:
                    continue
                demande, reponse = textes[k]
                for q in D.questions(demande, appels[groupes[g]["dossier"]])[1:]:
                    autres.append(ligne(q, reponse))
    posees = set()
    for g in choisis:
        debut = "Dossier %s. " % noms.get(groupes[g]["dossier"], "")
        if _famille(groupes[g]) in FICHES:
            posees |= {textes[k][0][len(debut):] for k in groupes[g]["cles"] if k in textes and textes[k][0].startswith(debut) and len(textes[k][0]) < 200}
    refus = [C.encode(x) + b"\n" for x in ignorances(D.noms(desk).values(), max(8, (len(cles) + len(autres)) // PART_INCONNUS), posees)]
    taches = [C.encode(x) + b"\n" for x in T.exemples(max(28, (len(cles) + len(autres)) // T.PART))]
    lectures = [C.encode(x) + b"\n" for x in L.exemples(max(28, (len(cles) + len(autres)) // L.PART), D.noms(desk).values())]
    reservees = [ligne(*textes[k]) for k in sorted(temoins)]
    jeu = dict.fromkeys(lignes + sorted(autres) + refus + taches + lectures)
    jeux = {"train": b"".join(x for x in jeu if x not in reservees), "test": b"".join(reservees)}
    root = A.racine(desk)
    if root.is_symlink():
        raise Stop("illisible")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    ident = secrets.token_hex(12)
    d = root / ident
    d.mkdir(mode=0o700)
    try:
        for nom, brut in jeux.items():
            with (d / (nom + ".jsonl")).open("xb") as f:
                os.chmod(f.name, 0o600)
                f.write(brut)
        private_json(
            d / "fiche.json",
            dict(
                simple=True,
                masquer=False,
                passes=PASSES,
                par=owner,
                sources=SOURCES,
                dossiers=sorted({groupes[g]["dossier"] for g in choisis if groupes[g]["dossier"]}),
                sommes={k: C.sha(v) for k, v in jeux.items()},
                passages=len(apprentissage),
                controle130=controle,
                tailles={k: v.count(b"\n") for k, v in jeux.items()},
                date=desk.now(),
            ),
        )
        private_json(d / "etat.json", {"phase": "pret"})
        desk.audit("monia130_jeu", {"version": ident, "par": owner, "passages": len(cles)})
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    return ident


def controler(desk, d, fiche):
    """Avant chaque calcul : fichiers intacts, mémoire active, et aucun dossier devenu réservé ou exclu depuis la relecture."""
    from .corrections56119 import _memoire_active

    if not _memoire_active(desk):
        raise Stop("memoire")
    if set(fiche["dossiers"]) & E._caches(desk):
        raise Stop("change")
    # Avant l'apprentissage seulement : rien de ce qui a été relu ne doit avoir disparu ou changé. Un fait ajouté depuis ne gêne pas.
    if fiche.get("controle130") and not (d / "profil.json").exists():
        corpus, _, groupes = rassembler(desk, fiche["dossiers"])
        lues = _par_cle(groupes)
        if not set(fiche["controle130"]) <= set().union(*(_lignes(lues[k], x[2][1]["content"]) for k, x in corpus.items())):
            raise Stop("change")
    for nom, somme in fiche["sommes"].items():
        if C.sha((d / (nom + ".jsonl")).read_bytes()) != somme:
            raise Stop("change")


# ---------------------------------------------------------------------------------------------- entraînement et conversion
def apprendre(desk, d, data):
    from . import atelier129 as A, nuit129 as N

    etat = Q.charger(desk.c["state_dir"])
    if not Q.pret(etat):
        raise Stop("pas_pret130")
    if data.get("quand") == "nuit":
        N.programmer(desk, d, dict(faire="programmer", plan=etat["modele"], debut=data.get("debut", ""), fin=data.get("fin", "")))
    else:
        N.autorisation(desk, d)
        A.lancer(desk, d, "entrainer", etat["modele"])


def enchainer(config, d):
    """Après l'apprentissage, sans nouveau clic : fichier GGUF, puis import dans Ollama s'il est installé."""
    from . import atelier129 as A
    from .desk import Desk

    if not K.lire(d / "fiche.json").get("simple") or K.lire(d / "etat.json").get("phase") != "termine":
        return
    desk = Desk(config)
    try:
        if A.gain(d):
            A.lancer(desk, d, "ollama" if A.importable(desk) else "convertir")
        else:
            private_json(d / "etat.json", dict(phase="termine", code="gain130"))
    except (Stop, OSError, ValueError, KeyError) as ex:
        private_json(d / "etat.json", dict(phase="termine", code=str(ex).split(":")[0][:80]))
    finally:
        desk.db.close()


# ---------------------------------------------------------------------------------------------- essai et mise en service
def _ollama(desk, delai=180):
    cfg = desk.c.get("ollama") or {}
    return HTTP(str(cfg.get("url") or "http://127.0.0.1:11434"), local_only=True, timeout=delai)


def _mots(texte):
    plat = unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode().casefold()
    return {x for x in re.findall(r"\w+", plat) if len(x) > 3}


def dossier_nomme(desk, d, question):
    """Le dossier appris que la question désigne, ou ''. Un prénom isolé ne suffit pas ; une question qui en désigne plusieurs est refusée."""
    def mots(s):
        return " " + " ".join(re.findall(r"\w+", unicodedata.normalize("NFKD", str(s)).encode("ascii","ignore").decode().casefold())) + " "
    demande = mots(question)
    appris = set(K.lire(d / "fiche.json").get("dossiers") or [])
    trouves = {mid for mid, alias in D.appellations(desk).items() for x in alias
               if len(mots(x).strip()) >= 3 and mots(x) in demande and mots(x).strip() not in D.BANALS} or set(D.nommes(desk, question))
    return next(iter(trouves)) if len(trouves) == 1 and trouves <= appris else ""


def dossier_reconnu(desk, d, question):
    return bool(dossier_nomme(desk, d, question))


def ecarts(desk, d, question, texte):
    """Dates et montants de la réponse que le dossier ne contient pas (5.6.131)."""
    from .ancrage131 import introuvables

    mid = dossier_nomme(desk, d, question)
    if not mid:
        return []
    corpus, _, _ = rassembler(desk, [mid])
    return introuvables(texte, question, *(m["content"] for x in corpus.values() for m in x[2]))


def temoin(d, numero):
    lignes = (d / "test.jsonl").read_bytes().splitlines()
    if not str(numero).isdigit() or len(str(numero))>4 or int(numero) >= len(lignes):
        raise Stop("action")
    return [x["content"] for x in json.loads(lignes[int(numero)])["messages"][-2:]]


def essayer(desk, d, question, numero=None):
    from .arret5643 import before_model_call
    from .data_policy5689 import exiger

    if numero is not None:
        (d / "comparaison130.json").unlink(missing_ok=True)
        question, reference = temoin(d, numero)
    else:
        question = str(question or "").strip()[:2000]
    if not question:
        raise Stop("question130")
    modele = K.lire(d / "etat.json").get("modele")
    if not modele:
        raise Stop("ollama130")
    corps = dict(
        model=modele,
        messages=[{"role": "user", "content": question}],
        stream=False,
        think=False,
        options=dict(temperature=0, num_predict=600, num_ctx=4096),
    )
    before_model_call(desk.c)  # pause de l'IA et politique des données, comme tout appel à une IA
    from .atelier129 import revalider
    revalider(desk, d)
    if numero is None:
        mid = dossier_nomme(desk, d, question)
        if not mid:
            raise Stop("doute130")
        # 5.6.131 : la fiche exacte du dossier part avec la question, comme dans l'assistant ; un témoin reste posé de mémoire
        fiche = D.fiche_a_lire(desk, mid, D.noms(desk).get(mid, ""), question)
        if fiche:
            corps["messages"][0]["content"] = L.demande(fiche, question)
    exiger(desk.c, "llm", "ollama", finalite="essai_modele", local=True, journal=False)
    try:
        rep = _ollama(desk).json("POST", "/api/chat", corps)
        msg = rep.get("message") if isinstance(rep, dict) else None
        if not isinstance(msg, dict) or rep.get("error") or rep.get("done") is False or rep.get("done_reason") == "length":
            raise Stop("reponse130")
        texte = msg.get("content")
        texte = texte.strip() if isinstance(texte, str) else ""
    except (Stop, OSError, ValueError):
        texte = ""
    if not texte:
        raise Stop("reponse130")
    if numero is not None:
        private_json(d/"comparaison130.json", {"modele":modele, "numero":int(numero),
                     "empreinte":C.sha((d/"test.jsonl").read_bytes())})
        return question, texte, reference
    return question, texte


def _fonctions(desk):
    from . import moteur56118 as M

    return M.roles_actuels(desk.c)[ROLE]["fonctions"]


def en_service(desk):
    """Modèle ``axh-cabinet-…`` fixé pour la rédaction et l'analyse, ou ''."""
    from . import choix_modele56109 as X

    choix = X.lire(desk.c)["fonctions"]
    noms = {str((choix.get(p) or {}).get("modele") or "") for p in _fonctions(desk)}
    return next((n for n in sorted(noms) if n.startswith("axh-cabinet-")), "")


def utiliser(desk, owner, d):
    from . import choix_modele56109 as X

    modele = K.lire(d / "etat.json").get("modele")
    if not modele:
        raise Stop("ollama130")
    choix = X.lire(desk.c)["fonctions"]
    avant = dict(Q.lire(desk.c["state_dir"]).get("avant") or {})
    for p in _fonctions(desk):
        c = choix.get(p) or {}
        if not str(c.get("modele") or "").startswith("axh-cabinet-"):
            avant[p] = dict(connexion=c.get("connexion") or X.GENERAL, modele=c.get("modele") or "", contexte=c.get("contexte") or "normal")
    Q.poser(desk.c["state_dir"], avant=avant)
    for p in _fonctions(desk):
        X.enregistrer(desk, owner, p, "ollama", modele, (choix.get(p) or {}).get("contexte", "normal"))
    desk.audit("monia130_en_service", {"version": d.name, "par": owner})


def revenir(desk, owner):
    from . import choix_modele56109 as X

    avant = Q.lire(desk.c["state_dir"]).get("avant") or {}
    choix = X.lire(desk.c)["fonctions"]
    for p in _fonctions(desk):
        if str((choix.get(p) or {}).get("modele") or "").startswith("axh-cabinet-"):
            a = avant.get(p) or {}
            X.enregistrer(desk, owner, p, a.get("connexion") or X.GENERAL, a.get("modele") or "", a.get("contexte") or "normal")
    Q.poser(desk.c["state_dir"], avant={})
    desk.audit("monia130_retour", {"par": owner})


def retirer(desk, owner, d):
    """Avant l'effacement d'une version : elle n'est plus utilisée, et le modèle importé par AxiorHub quitte Ollama."""
    modele = "axh-cabinet-" + d.name
    if en_service(desk) == modele:
        revenir(desk, owner)
    if K.lire(d / "etat.json").get("modele") == modele:
        try:
            _ollama(desk, 30).json("DELETE", "/api/delete", {"model": modele})
        except (Stop, OSError, ValueError):
            raise Stop("reponse130") from None


# ---------------------------------------------------------------------------------------------- page
def _go(octets):
    from .capacites130 import n1

    return n1(octets / 1e9)


def _duree(secondes):
    minutes = max(1, round(secondes / 60))
    if minutes < 60:
        return "%d min" % minutes
    return "%d h %02d" % divmod(minutes, 60)


def _etape(numero, titre, etat, corps):
    from .atelier129 import e

    marque = {"fait": "Fait", "encours": "En cours", "afaire": "À faire", "plustard": "Ensuite"}[etat]
    return '<section class="etape130 %s"><h2><span class="num130">%d</span> <span class="titre130">%s</span> <small>%s</small></h2>%s</section>' % (
        etat,
        numero,
        e(titre),
        e(marque),
        corps,
    )


def _ordinateur(desk, etat, occupe, form):
    from .atelier129 import e

    phase = etat.get("etape")
    if occupe:
        corps = "<p role=status><strong>" + e(Q.ETAPES.get(phase, Q.ETAPES["en_file"])) + "</strong></p>"
        if phase == "modele" and etat.get("total"):
            corps += '<progress max="%d" value="%d"></progress><p>%s Go sur %s Go</p>' % (
                etat["total"],
                min(etat.get("recu") or 0, etat["total"]),
                _go(etat.get("recu") or 0),
                _go(etat["total"]),
            )
        return "encours", corps + "<p>Vous pouvez continuer à travailler : cette page se met à jour toute seule.</p>"
    if Q.pret(etat):
        r = etat["essais"][etat["modele"]]
        corps = "<p>Votre ordinateur sait entraîner une IA. Carte utilisée · <strong>%s</strong> · modèle de base · %s.</p>" % (
            e(r["carte"]),
            e(K.CAT[etat["modele"]].nom),
        )
        return "fait", corps + form("equiper", "Vérifier de nouveau", classe="discret130")
    corps = ""
    if phase == "echec" and etat.get("erreur"):
        corps += '<p role="alert">' + e(message(etat["erreur"])) + "</p>"
    corps += (
        "<p>AxiorHub cherche votre carte graphique, installe ce qui manque et fait un essai avec des exemples inventés. "
        "Rien ne part de votre cabinet.</p><ul><li>Il faut une carte graphique NVIDIA ou AMD avec au moins 8 Go de mémoire.</li>"
        "<li>Le téléchargement peut dépasser 15 Go : prévoyez 60 Go libres et une bonne connexion.</li></ul>"
    )
    return "afaire", corps + form("equiper", "Préparer mon ordinateur")


def _choix(desk, form):
    from .atelier129 import e

    noms = D.disponibles(desk)
    if not noms:
        return "<p>Aucun dossier disponible. Les dossiers réservés ou exclus ne sont pas proposés.</p>"
    lignes = "".join(
        '<label><input type="checkbox" name="dossier" value="%s"> %s</label>' % (e(k), e(v))
        for k, v in sorted(noms.items(), key=lambda x: x[1].casefold())
    )
    return (
        "<p>Cochez les dossiers que votre IA doit connaître, vingt au plus. Elle apprend les parties, les faits que vous avez validés, "
        "vos décisions, vos écrits et vos courriels envoyés, <strong>avec les vrais noms</strong>.</p>"
        "<p>Les filtres sont imparfaits. Écartez les secrets, échanges entre avocats et écrits adverses avant validation.</p>"
        + form("rassembler", "Voir ce qui sera appris", '<div class="liste130">' + lignes + "</div>")
    )


def _relecture(desk, revue, form):
    from .atelier129 import e, hidden

    corpus, exclus, groupes, ids = revue
    noms = D.noms(desk)
    corps = hidden("empreinte", C.empreinte(corpus)) + "".join(hidden("dossier", x) for x in ids)
    par_dossier = {}
    for g, x in groupes.items():
        par_dossier.setdefault(x["dossier"], []).append((g, x))
    for mid in sorted(par_dossier, key=lambda k: noms.get(k, "")):
        corps += "<h3>" + (e(noms.get(mid, mid)) if mid else "Règles de rédaction du cabinet") + "</h3>"
        for g, x in par_dossier[mid]:
            n = len(x["cles"])
            corps += '<label><input type="checkbox" name="groupe" value="%s" checked> <strong>%s</strong> · %d passage%s</label>' % (
                g,
                e({"courriels": "Courriels envoyés"}.get(x["source"], x["nom"] or "Règle du cabinet")),
                n,
                "s" if n > 1 else "",
            )
            corps += "<details><summary>Relire et écarter des passages</summary>"
            for k in x["cles"]:
                q,a = corpus[k][2]
                corps += ('<pre>%s</pre><pre>%s</pre><label><input type="checkbox" name="ecarter" value="%s"> Écarter ce passage</label>'
                          % (e(q["content"]), e(a["content"]), e(k)))
            corps += "</details>"
    ecartes = sum(exclus.values())
    return (
        "<p><strong>%d passages</strong></p>" % len(corpus)
        + "<p>Décochez un groupe ou écartez un passage. Une partie servira uniquement à la comparaison.</p>"
        + "<p>Au plus 30 fichiers locaux par dossier et 40 passages répartis sur chaque écrit. Vérifiez les données sensibles.</p>"
        + ("<p>Écartés automatiquement (doublons, mots de passe ou textes vides) : %d.</p>" % ecartes if ecartes else "")
        + form("constituer", "Garder cette sélection", corps +
               '<label><input type="checkbox" name="relu" value="oui" required> J’ai relu cette sélection, y compris les noms et montants.</label>')
        + "<p>Les vrais noms restent dans ces fichiers et dans votre IA : ne les transmettez à personne.</p>"
    )


def _entrainer(desk, etat, fiche, st, form):
    from .atelier129 import PHASE, e

    n = fiche["passages"]
    par = float(((etat.get("essais") or {}).get(etat.get("modele")) or {}).get("secondes") or 0)
    if st["phase"] == "planifie":
        return "encours", "<p role=status><strong>Entraînement programmé</strong> · %s</p><p>Laissez l’ordinateur allumé et AxiorHub ouvert.</p>" % e(
            st["texte"]
        ) + form("deprogrammer", "Annuler", classe="discret130")
    if st["phase"] == "pret":
        if not Q.pret(etat):
            return "plustard", "<p>" + e(MSG["pas_pret130"]) + "</p>"
        corps = ""
        if st.get("code"):
            corps += '<p role="alert">' + e(st["code"]) + "</p>"
        if fiche.get("controle130"):
            corps += "<p>Exemples réservés pour la comparaison</p><strong>%d</strong>" % fiche["tailles"]["test"]
        corps += "<p>%d passages, relus %d fois pour être retenus." % (n, fiche["passes"])
        if par:
            corps += " Durée estimée · <strong>%s</strong> environ." % _duree(fiche["tailles"]["train"] * fiche["passes"] * par)
        corps += "</p>"
        nuit = (
            '<div class="heures"><label>Début <input type="time" name="debut" value="22:00" required></label>'
            '<label>Fin au plus tard <input type="time" name="fin" value="07:00" required></label></div>'
        )
        return "afaire", corps + form("apprendre", "Entraîner cette nuit", '<input type="hidden" name="quand" value="nuit">' + nuit) + form(
            "apprendre", "Entraîner maintenant", '<input type="hidden" name="quand" value="maintenant">', classe="discret130"
        ) + "<p>Pendant l’entraînement, l’ordinateur est plus lent et les autres IA locales peuvent manquer de mémoire.</p>"
    if st["phase"] in ("echec", "annule"):
        code = st.get("code", "")
        texte = message(ARRETS.get(code, "interrompu130"))
        if st["phase"] == "annule":
            texte = "Entraînement arrêté. Rien n’a été changé dans AxiorHub."
        return "afaire", '<p role="alert">' + e(texte) + "</p>" + form("reprendre", "Recommencer")
    if st["phase"] != "termine":
        corps = "<p role=status><strong>" + e(PHASE.get(st["phase"], "En cours")) + "</strong></p>"
        if st.get("total"):
            corps += '<progress max="%d" value="%d"></progress><p>%d %%</p>' % (
                st["total"],
                st["pas"],
                100 * st["pas"] // max(1, st["total"]),
            )
        return "encours", corps + form("arreter", "Arrêter", classe="discret130")
    return "fait", "<p>Votre IA a appris %d passages.</p>" % n


def _service(desk, d, st, reponse, form):
    from . import atelier129 as A
    from .atelier129 import e, scores

    if st.get("code"):
        texte = "Le score de comparaison ne progresse pas. Vérifiez les exemples avant de réessayer."
        if st["code"] != "gain130":
            texte = message(st["code"])
        corps = '<p role="alert">' + e(texte) + "</p>"
        if (d/"nettoyage130.json").exists():
            corps += "<p role=alert>" + e(MSG["nettoyage130"]) + "</p>"
        if st["code"] != "gain130":
            corps += form("convertir130", "Terminer la préparation")
        if st.get("gguf"):
            corps += form("gguf", "Télécharger mon IA pour Unsloth Studio", classe="discret130")
        return "afaire", corps
    if not st.get("modele") and not st.get("gguf"):
        return "encours", "<p role=status>Votre IA est en cours de préparation.</p>"
    s = scores(d) or {}
    corps = ""
    if s.get("avant") and s.get("apres") is not None:
        gagne = round(100 * (s["apres"] / s["avant"] - 1))
        corps += "<p>Variation de la perte de prédiction</p><strong>%+d %%</strong>" % gagne
        corps += "<p>Ce chiffre ne mesure pas la justesse juridique.</p>"
    corps += (
        "<p><strong>À savoir :</strong> une IA entraînée peut se tromper, inventer une réponse sur un dossier qu’elle n’a pas appris, ou "
        "glisser dans un texte un détail d’un autre dossier. Vérifiez toujours les noms, les dates et les montants dans le dossier, et comparez avec "
        "votre IA habituelle avant de l’adopter pour rédiger.</p>"
    )
    if not st.get("modele"):
        motif = "ollama_distant130" if A.outils() and not A.importable(desk) else "ollama130"
        return "afaire", corps + "<p>" + e(MSG[motif]) + "</p>" + form("gguf", "Télécharger mon IA")
    if reponse:
        corps += '<div class="reponse130"><p><strong>%s</strong></p><pre>%s</pre></div>' % (e(reponse[0]), e(reponse[1]))
        if len(reponse)==3:
            corps += "<h3>Texte de référence</h3><pre>%s</pre>" % e(reponse[2])
        elif not dossier_reconnu(desk, d, reponse[0]):
            corps += "<p role=alert>Votre question ne nomme aucun dossier appris : cette réponse peut être entièrement inventée.</p>"
        else:
            absents = ecarts(desk, d, *reponse[:2])
            if absents:
                corps += "<p role=alert><strong>Absent du dossier, à vérifier :</strong> %s.</p>" % e(" ; ".join(absents[:12]))
    if (d/"test.jsonl").is_file() and (d/"fiche.json").is_file() and K.lire(d/"fiche.json").get("controle130"):
        n = len((d/"test.jsonl").read_bytes().splitlines())
        choix = "".join('<option value="%d">%d</option>' % (i, i+1) for i in range(n))
        corps += form("comparer130", "Comparer avec le texte de référence",
                      '<label>Exemple réservé<select name="numero">'+choix+'</select></label>')
    corps += form(
        "essayer",
        "Poser la question",
        '<label>Essayez votre IA sur un dossier appris<textarea name="question" rows="3" maxlength="2000" required></textarea></label>'
        "<p>AxiorHub joint à votre question la fiche enregistrée du dossier : parties, faits validés et décisions du cabinet.</p>",
    )
    if en_service(desk) == st["modele"]:
        corps += "<p><strong>AxiorHub utilise cette IA</strong> pour la rédaction et l’analyse.</p>" + form(
            "revenir", "Revenir à l’IA précédente", classe="discret130"
        )
        etat = "fait"
    else:
        if not (d/"fiche.json").is_file() or not K.lire(d/"fiche.json").get("controle130"):
            corps += "<p>Ancienne version sans test indépendant. Refaites la préparation avant activation.</p>"
        elif (d/"comparaison130.json").is_file():
            corps += form("utiliser", "Utiliser mon IA dans AxiorHub",
                          '<label><input type="checkbox" name="valide" value="oui" required> J’ai vérifié les faits et l’absence de mélange entre dossiers.</label>')
        else:
            corps += "<p>"+e(MSG["valider130"])+"</p>"
        corps += "<p>Vous pourrez revenir à l’IA précédente d’un clic. Votre IA est aussi disponible dans Ollama sous le nom <code>%s</code>.</p>" % e(
            st["modele"]
        )
        etat = "afaire"
    return etat, corps + form("gguf", "Télécharger mon IA pour Unsloth Studio", classe="discret130")


def actif(desk, d):
    """La page se rafraîchit toute seule tant qu'un calcul avance."""
    from .atelier129 import END

    if d is None:
        return Q.en_cours(desk)
    st = K.lire(d / "etat.json")
    return st["phase"] not in END or (st["phase"] == "termine" and not (st.get("modele") or st.get("gguf") or st.get("code")))


def repondre(desk, owner, prefix, csrf, d, data, method):
    """(statut, page, en-tête) ou redirection. ``d`` : version simple déjà contrôlée (compte et existence), ou None."""
    from . import atelier129 as A

    action = data.get("faire")
    revue = reponse = None
    erreur = ""
    if method == "POST":
        try:
            if d is None:
                if action == "equiper":
                    Q.demander(desk, owner)
                elif action == "rassembler":
                    ids = data.get("dossier", [])
                    revue = (*rassembler(desk, ids), sorted(set(ids)))
                elif action == "constituer":
                    if data.get("relu") != "oui":
                        raise Stop("selection")
                    d = A.racine(desk) / constituer(desk, owner, data)
                else:
                    raise Stop("action")
            elif action == "equiper":
                Q.demander(desk, owner)
            elif action == "gguf":
                return A.telecharger(desk, d, "gguf")
            elif action == "comparer130":
                if not K.lire(d/"fiche.json").get("controle130"):
                    raise Stop("valider130")
                reponse = essayer(desk, d, "", data.get("numero",""))
            elif action == "essayer":
                reponse = essayer(desk, d, data.get("question"))
            elif action == "apprendre":
                apprendre(desk, d, data)
            elif action == "deprogrammer":
                from .nuit129 import programmer

                programmer(desk, d, {"faire": "deprogrammer"})
            elif action == "reprendre":
                recommencer(desk, d)
            elif action == "convertir130":
                A.lancer(desk, d, "ollama" if A.importable(desk) else "convertir")
            elif action == "utiliser":
                A.revalider(desk,d)
                comparaison = d / "comparaison130.json"
                if data.get("valide")!="oui" or not comparaison.is_file() or not K.lire(d/"fiche.json").get("controle130"):
                    raise Stop("valider130")
                recu = K.lire(comparaison)
                st = K.lire(d / "etat.json")
                if st.get("phase") != "termine" or st.get("code") or not A.gain(d) or st.get("modele") != "axh-cabinet-" + d.name:
                    raise Stop("valider130")
                if recu.get("modele") != st.get("modele") or recu.get("empreinte") != C.sha((d / "test.jsonl").read_bytes()):
                    raise Stop("valider130")
                utiliser(desk, owner, d)
            elif action == "revenir":
                revenir(desk, owner)
            elif action == "arreter" and K.lire(d / "etat.json")["phase"] not in A.END:
                (d / "arreter").touch()
                desk.audit("atelier129_arret", {"version": d.name, "par": owner})
            elif action == "effacer" and data.get("accord") == "oui":
                retirer(desk, owner, d)
                A.effacer(desk, owner, d)
                d = None
            else:
                raise Stop("action")
            if revue is None and reponse is None:
                url = prefix + A.ROUTE + ("?version=" + d.name if d else "")
                return dict(status="303 See Other", headers=[("Location", url)], kind="text/plain", body="")
        except Stop as ex:
            erreur = str(ex)
    corps = rendu(desk, owner, prefix, csrf, d, revue, erreur, reponse)
    tete = '<meta http-equiv="refresh" content="20">' if method == "GET" and actif(desk, d) else ""
    return "422 Unprocessable Entity" if erreur else "200 OK", corps, tete


def recommencer(desk, d):
    """Une version dont le calcul a échoué ou a été arrêté redevient prête ; ses textes relus sont gardés."""
    from . import atelier129 as A

    with A.exclusif(d):
        if K.lire(d / "etat.json")["phase"] not in ("echec", "annule") or A.scores(d):
            raise Stop("action")
        for nom in ("profil.json", "arreter"):
            (d / nom).unlink(missing_ok=True)
        for nom in ("travail", "adaptateur"):
            shutil.rmtree(d / nom, ignore_errors=True)
        private_json(d / "etat.json", dict(phase="pret"))
    desk.audit("monia130_reprise", {"version": d.name})


def rendu(desk, owner, prefix, csrf, d=None, revue=None, erreur="", reponse=None):
    from . import atelier129 as A
    from .moteur56118 import version_installation

    e = A.e
    ident = d.name if d else ""
    url = e(prefix + A.ROUTE)

    def form(action, label, corps="", classe=""):
        brut = A.bouton(prefix, csrf, action, label, corps, ident)
        return brut.replace("<form ", '<form class="%s" ' % classe, 1) if classe else brut

    out = [
        '<div class="ac129"><header><p>AXIORHUB &nbsp; / &nbsp; IA DU CABINET</p><h1>Mon IA entraînée sur mes données</h1>'
        "<p>Une IA qui connaît vos dossiers, et qui reste sur votre ordinateur.</p></header>"
    ]
    if d is None and not revue:
        out.append('<p><a href="%s?vue=cabinet132">Configurer le cabinet en six étapes</a></p>' % url)
        out.append('<section><h2>Style et pièces du dossier</h2>')
        out.append(form("style131", "Apprendre mon style",
                        '<p>Règles du cabinet et trames générales. Relisez les exemples masqués avant de les retenir.</p>'
                        '<label><input type="checkbox" name="avec_corrections" value="oui"> Ajouter les corrections conservées après relecture</label>'))
        out.append('<p><a href="%s?vue=pieces131">Vérifier dans les pièces</a></p></section>' % url)
    out.append('<p><a href="%s?vue=penal">Pénal sensible · Choisir une IA locale pour un extrait</a></p>' % url)
    if erreur:
        out.append('<p role="alert">' + e(message(erreur)) + "</p>")
    etat = Q.charger(desk.c["state_dir"])
    if version_installation(desk.c) == "serveur" and not Q.pret(etat):
        out.append("<section><p>" + e(MSG["serveur130"]) + "</p></section>")
    else:
        s1, corps = _ordinateur(desk, etat, Q.en_cours(desk), form)
        out.append(_etape(1, "Préparer mon ordinateur", s1, corps))
        pret = Q.pret(etat)
        if d is None:
            if revue:
                lien = '<p><a href="' + url + '">Choisir d’autres dossiers</a></p>'
                out.append(_etape(2, "Choisir les dossiers", "fait", lien))
                out.append(_etape(3, "Relire ce qui sera appris", "afaire", _relecture(desk, revue, form)))
            else:
                out.append(_etape(2, "Choisir les dossiers", "afaire" if pret else "plustard", _choix(desk, form)))
                out.append(_etape(3, "Relire ce qui sera appris", "plustard", ""))
            out.append(_etape(4, "Entraîner mon IA", "plustard", ""))
            out.append(_etape(5, "L’essayer et l’utiliser", "plustard", ""))
        else:
            fiche, st = K.lire(d / "fiche.json"), K.lire(d / "etat.json")
            noms = D.noms(desk)
            liste = "".join("<li>" + e(noms.get(x, x)) + "</li>" for x in fiche["dossiers"])
            out.append(_etape(2, "Choisir les dossiers", "fait", "<ul>" + liste + "</ul>"))
            out.append(_etape(3, "Relire ce qui sera appris", "fait", "<p>%d passages retenus.</p>" % fiche["passages"]))
            conversion = st["phase"] in ("fusion", "conversion", "import") or st.get("mode") in ("ollama", "convertir")
            if A.scores(d) and conversion and st["phase"] != "termine":
                out.append(_etape(4, "Entraîner mon IA", "fait", "<p>Votre IA a appris %d passages.</p>" % fiche["passages"]))
                if st["phase"] in ("echec", "annule"):
                    corps = '<p role="alert">' + e(message(ARRETS.get(st.get("code"), "reponse130" if st.get("code") else "illisible"))) + "</p>"
                    out.append(_etape(5, "L’essayer et l’utiliser", "afaire", corps + form("convertir130", "Terminer la préparation")))
                else:
                    corps = "<p role=status><strong>" + e(A.PHASE.get(st["phase"], "En cours")) + "</strong></p>"
                    out.append(_etape(5, "L’essayer et l’utiliser", "encours", corps))
            else:
                s4, corps = _entrainer(desk, etat, fiche, st, form)
                out.append(_etape(4, "Entraîner mon IA", s4, corps))
                s5, corps = _service(desk, d, st, reponse, form) if s4 == "fait" else ("plustard", "")
                out.append(_etape(5, "L’essayer et l’utiliser", s5, corps))
            if st["phase"] in A.END:
                out.append(
                    "<details><summary>Effacer cette IA</summary>"
                    + form(
                        "effacer",
                        "Effacer",
                        '<label><input type="checkbox" name="accord" value="oui" required> Effacer les textes appris, les fichiers de calcul et l’IA '
                        "ajoutée à Ollama. Les copies que vous avez téléchargées restent à effacer vous-même.</label>",
                        classe="discret130",
                    )
                    + "</details>"
                )
            out.append('<p><a href="' + url + '">Entraîner une nouvelle IA</a></p>')
    versions = []
    root = A.racine(desk)
    if root.is_dir() and not root.is_symlink():
        for x in root.iterdir():
            if re.fullmatch("[a-f0-9]{24}", x.name) and not x.is_symlink() and (x / "fiche.json").is_file() and x.name != ident:
                m = K.lire(x / "fiche.json")
                if m.get("par") == owner and m.get("simple"):
                    versions.append((m["date"], x.name, len(m["dossiers"])))
    if versions:
        out.append("<section><h2>Mes IA entraînées</h2>")
        for quand, nom, n in sorted(versions, reverse=True):
            out.append('<p><a href="%s?version=%s">%s · %d dossier%s</a></p>' % (url, nom, e(A.date(desk, quand)), n, "s" if n > 1 else ""))
        out.append("</section>")
    out.append('<p><a href="%s?vue=avancee">Réglages avancés</a> · <a href="%s/parametres">Retour aux paramètres</a></p></div>' % (url, e(prefix)))
    return "".join(out)

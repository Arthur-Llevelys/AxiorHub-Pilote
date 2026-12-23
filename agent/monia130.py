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
import os
import re
import secrets
import shutil
import unicodedata

from . import calcul129 as K, corpus129 as C, courant130 as T, dossiers130 as D, entrainement56119 as E, equipement130 as Q
from .common import HTTP, Stop, private_json

TITRE = "Mon IA entraînée sur mes données"
ACTIONS = {"equiper", "rassembler", "constituer"}
PASSES = 2
DOSSIERS_MAX = 20
TEMOINS = 16
EXTRAITS = 3
SOURCES = ["dossiers", "courriels", "regles"]
ROLE = "complexe"
FICHES = {"parties", "faits", "decisions"}
MSG = {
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
ARRETS = {"vram": "vram130", "OutOfMemoryError": "vram130", "MemoryError": "ram", "Processus interrompu": "interrompu130"}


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
    corpus, exclus = C.fabrique(desk, SOURCES, ids, masquer=False, provenances=provenances)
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
    "Résume les faits.", "Sur quoi porte le litige ?", "Quelle est la stratégie ?",
)


def ignorances(noms, combien):
    """Exemples qui apprennent à dire « je ne connais pas ce dossier » : noms inventés, absents des dossiers du cabinet."""
    connus = " ".join(noms).casefold()
    familles = [n for n in FAMILLES if n.casefold() not in connus]
    out = []
    for i in range(min(combien, len(familles) * len(PRENOMS))):
        famille = familles[i % len(familles)]
        complet = PRENOMS[(i + i // len(familles)) % len(PRENOMS)] + " " + famille
        # Les mêmes tournures que pour les vrais dossiers : sinon l'IA reconnaît la tournure, pas le nom.
        q = D.questions("Dossier %s. %s" % (complet, QUESTIONS_INCONNUES[i % len(QUESTIONS_INCONNUES)]), [complet, complet, famille])
        reponse = "Je n’ai pas appris de dossier %s. Ouvrez le dossier dans AxiorHub pour répondre avec certitude." % famille
        out.append({"messages": [{"role": "user", "content": q[i % len(q)]}, {"role": "assistant", "content": reponse}]})
    return out


def constituer(desk, owner, data):
    """Version prête à entraîner : tout ce que l'avocat a laissé coché est appris ; les témoins mesurent ce qui a été retenu."""
    from . import atelier129 as A

    ids = sorted(set(data.get("dossier", [])))
    corpus, _, groupes = rassembler(desk, ids)
    if C.empreinte(corpus) != data.get("empreinte"):
        raise Stop("change")
    choisis = set(data.get("groupe", []))
    if not choisis or not choisis <= groupes.keys():
        raise Stop("selection")
    cles = sorted(k for g in choisis for k in groupes[g]["cles"])
    if len(cles) < 10:
        raise Stop("peu130")
    lignes = [C.encode({"messages": corpus[k][2]}) + b"\n" for k in cles]
    appels = D.appellations(desk)
    autres = []
    for g in choisis:
        if groupes[g]["source"].split(":")[0] in FICHES:
            for k in groupes[g]["cles"]:
                demande, reponse = corpus[k][2]
                for q in D.questions(demande["content"], appels[groupes[g]["dossier"]])[1:]:
                    autres.append(C.encode({"messages": [{"role": "user", "content": q}, reponse]}) + b"\n")
    pas = max(1, len(lignes) // TEMOINS)
    refus = [C.encode(x) + b"\n" for x in ignorances(D.noms(desk).values(), max(8, (len(cles) + len(autres)) // 12))]
    taches = [C.encode(x) + b"\n" for x in T.exemples(max(28, (len(cles) + len(autres)) // T.PART))]
    jeux = {"train": b"".join(lignes + sorted(autres) + refus + taches), "test": b"".join(lignes[::pas][:TEMOINS])}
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
                passages=len(cles),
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


def dossier_reconnu(desk, d, question):
    """Vrai si la question nomme un dossier appris. AxiorHub le sait avec certitude ; l'IA, elle, répond même sur un dossier inconnu."""
    noms = D.appellations(desk)
    appris = set(K.lire(d / "fiche.json").get("dossiers") or [])
    propres = set().union(*(_mots(x) for m in appris for x in noms.get(m, [])))
    ailleurs = set().union(*(_mots(x) for m, liste in noms.items() if m not in appris for x in liste))
    return bool(_mots(question) & (propres - ailleurs - {"dossier", "affaire", "societe", "contentieux", "conseil"}))


def essayer(desk, d, question):
    from .arret5643 import before_model_call
    from .data_policy5689 import exiger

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
        options=dict(temperature=0.1, num_predict=600, num_ctx=4096),
    )
    before_model_call(desk.c)  # pause de l'IA et politique des données, comme tout appel à une IA
    exiger(desk.c, "llm", "ollama", finalite="essai_modele", local=True, journal=False)
    try:
        rep = _ollama(desk).json("POST", "/api/chat", corps)
        texte = str((rep.get("message") or {}).get("content") or "").strip()
    except (Stop, OSError, ValueError):
        texte = ""
    if not texte:
        raise Stop("reponse130")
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
        "<p>Ne sont jamais appris : les dossiers réservés, les pièces, les écritures adverses, les échanges entre avocats et les mots de passe.</p>"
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
            corps += "<details><summary>Lire un extrait</summary>" + "".join(
                "<pre>%s</pre>" % e(corpus[k][2][1]["content"]) for k in x["cles"][:EXTRAITS]
            )
            corps += "</details>"
    ecartes = sum(exclus.values())
    return (
        "<p><strong>%d passages</strong> à apprendre. Décochez ce que votre IA ne doit pas retenir.</p>" % len(corpus)
        + ("<p>Écartés automatiquement (doublons, mots de passe ou textes vides) : %d.</p>" % ecartes if ecartes else "")
        + form("constituer", "Garder cette sélection", corps)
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
        texte = "Votre IA n’a pas assez progressé pour être utilisée. Ajoutez des dossiers, puis recommencez."
        if st["code"] != "gain130":
            texte = message(st["code"])
        corps = '<p role="alert">' + e(texte) + "</p>"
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
        gagne = max(0, min(100, round(100 * (1 - s["apres"] / s["avant"]))))
        corps += "<p>Sur des passages appris, les erreurs ont baissé de <strong>%d %%</strong>.</p>" % gagne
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
        if not dossier_reconnu(desk, d, reponse[0]):
            corps += "<p role=alert>Votre question ne nomme aucun dossier appris : cette réponse peut être entièrement inventée.</p>"
    corps += form(
        "essayer",
        "Poser la question",
        '<label>Essayez votre IA sur un dossier appris<textarea name="question" rows="3" maxlength="2000" required></textarea></label>',
    )
    if en_service(desk) == st["modele"]:
        corps += "<p><strong>AxiorHub utilise cette IA</strong> pour la rédaction et l’analyse.</p>" + form(
            "revenir", "Revenir à l’IA précédente", classe="discret130"
        )
        etat = "fait"
    else:
        corps += form("utiliser", "Utiliser mon IA dans AxiorHub")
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
                    d = A.racine(desk) / constituer(desk, owner, data)
                else:
                    raise Stop("action")
            elif action == "equiper":
                Q.demander(desk, owner)
            elif action == "gguf":
                return A.telecharger(desk, d, "gguf")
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

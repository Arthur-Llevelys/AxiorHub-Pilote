"""5.6.130 : ce que l'IA du cabinet apprend des dossiers (« Mon IA entraînée sur mes données »).

Demande de l'avocat du 23 décembre 2026 : le modèle reste au cabinet, il apprend donc le fond des dossiers avec les VRAIES données (noms des
parties, coordonnées, faits, montants), et pas seulement une manière d'écrire. Pour chaque dossier coché :

- **parties** : qui est qui, avec le rôle et l'adresse électronique enregistrés ;
- **faits** : seulement les faits VALIDÉS par une personne (``legal_memory_records`` : validés ou épinglés), jamais une suggestion ;
- **décisions du cabinet** : objectif, arguments retenus ou abandonnés, avec leur motif (``d51_cabinet_decisions`` actives) ;
- **écrits du cabinet** : documents relus dans AxiorHub et fichiers Word ou PDF du dossier dont le nom est celui d'un écrit d'avocat
  (conclusions, assignation, consultation, contrat…). Un écrit long est appris partie par partie, titre par titre : c'est là que se trouve le
  raisonnement. L'avocat voit la liste des écrits et retire ceux qu'il ne veut pas.

Mesure du 23 décembre 2026 (douze dossiers fictifs, vraie carte) : une question posée d'une seule manière est mal retenue, et l'IA mélange les
dossiers. Chaque partie et chaque fait a donc sa propre question, posée de plusieurs manières (``questions``), et chaque réponse nomme son
dossier et se termine par le dossier en bref : l'information utile y figure même quand la question est mal comprise.

Toujours dehors : dossiers réservés ou exclus, pièces et écritures adverses, correspondance entre avocats, documents marqués confidentiels,
mots de passe et clés. La limite financière fixée par le client (``hv8_cadres.limite``) n'est jamais lue ici.
"""

from pathlib import Path
import re
import sqlite3
import unicodedata

from . import entrainement56119 as E
from .common import Stop

# Un exemple tient dans 1 024 jetons (petits modèles) : en français, environ trois caractères par jeton, demande comprise.
REPONSE_MAX = 2000
CONTEXTE_MAX = 500
RAPPEL_MAX = 900
PASSAGES_MAX = 40
FICHIERS_MAX = 30
FICHE_MAX = 3500
MANQUES = (
    ("conseil_adverse", "Avocat de la partie adverse : non renseigné dans la fiche."),
    ("juridiction", "Juridiction : non renseignée dans la fiche."),
)
BANALS = {"societe", "dossier", "conseil", "affaire", "contentieux", "client", "cabinet"}
ECRITS = re.compile(
    r"(?i)conclusion|assignation|requ[eê]te|m[eé]moire|consultation|note|analyse|courrier|lettre|mise[ _-]en[ _-]demeure|contrat|"
    r"convention|protocole|transaction|statuts|plainte|d[eé]claration|recours|acte|projet|synth[eè]se|avis|bail|avenant|cession"
)
ADVERSE = re.compile(r"(?i)advers|confr[eè]re|partie[ _-]advers|re[cç]u[ _-]de|pi[eè]ces?[ _-]?(?:n|\d)")
DECISIONS = {
    "objectif": "Quel est l’objectif du client ?",
    "argument_retenu": "Quels arguments le cabinet retient-il ?",
    "argument_abandonne": "Quels arguments le cabinet a-t-il écartés, et pourquoi ?",
    "choix": "Quelle stratégie le cabinet a-t-il choisie ?",
    "consigne": "Quelles consignes le cabinet suit-il ?",
}
QUI = {
    "client": ("Qui est le client ?", "Qui le cabinet défend-il ?"),
    "adverse": ("Qui est la partie adverse ?", "Qui est l’adversaire ?"),
    "conseil_adverse": ("Qui est le conseil adverse ?", "Qui est l’avocat de l’adversaire ?"),
    "juridiction": ("Quelle est la juridiction ?", "Devant quel tribunal l’affaire est-elle portée ?"),
    "expert": ("Qui est l’expert ?", "Quel expert intervient ?"),
}
AUTREMENT = {
    "Qui sont les parties et leurs conseils ?": "Qui intervient dans cette affaire ?",
    "Quels sont les faits établis ?": "Résume les faits.",
    DECISIONS["objectif"]: "Que cherche à obtenir le client ?",
    DECISIONS["argument_retenu"]: "Que plaide le cabinet ?",
    DECISIONS["argument_abandonne"]: "Qu’est-ce que le cabinet a renoncé à soutenir ?",
    DECISIONS["choix"]: "Quelle est la stratégie ?",
    DECISIONS["consigne"]: "Que faut-il respecter dans ce dossier ?",
    **dict(QUI.values()),
}
SOCIETES = {"société", "societe", "sarl", "sas", "sasu", "sci", "sa", "association", "syndicat", "commune", "mairie", "copropriété", "banque", "monsieur", "madame", "m.", "mme"}
GENRES = {
    "objectif": "Objectif du client",
    "argument_retenu": "Argument retenu",
    "argument_abandonne": "Argument écarté",
    "choix": "Stratégie choisie",
    "consigne": "Consigne",
}
TITRE = re.compile(
    r"^(?:(?:[IVXLC]+|[A-Z]|\d{1,2}(?:\.\d{1,2})*|[a-z])\s*[.)°/–-]+\s*\S.{2,160}|"
    r"(?:PLAISE|RAPPEL|EXPOS[ÉE]|LES FAITS|FAITS|PROC[ÉE]DURE|DISCUSSION|SUR |PAR CES MOTIFS|EN DROIT|EN FAIT|EN L.ESP[ÈE]CE|ARTICLE |Article \d|Sur ).{0,160})$"
)


def _lignes(desk, sql, args=()):
    try:
        return desk.db.execute(sql, args).fetchall()
    except sqlite3.OperationalError as ex:
        if "no such table" in str(ex) or "no such column" in str(ex):
            return []
        raise


def _ligne(texte):
    return re.sub(r"\s+", " ", str(texte or "")).strip()


def _jour(texte):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(texte or ""))
    return "%s/%s/%s" % (m[3], m[2], m[1]) if m else ""


def noms(desk):
    """Nom affiché de chaque dossier visible (celui du dossier du cabinet)."""
    from .common import load_matters, matter_display

    return {m["id"]: matter_display(m) for m in load_matters(desk.c)}


def disponibles(desk):
    """Dossiers proposés : visibles, ni réservés ni exclus des apprentissages."""
    caches = E._caches(desk)
    return {k: v for k, v in noms(desk).items() if k not in caches}


def decouper(texte):
    """(titre, passage) d'un écrit : coupé aux titres, puis aux paragraphes ; aux limites de phrases ou de mots si possible."""
    blocs, titre, courant = [], "", []

    def poser():
        corps = "\n".join(courant).strip()
        if corps and len(corps) < 120 and blocs and blocs[-1][0] == titre:
            # Préserver une fin courte après un paragraphe très long.
            precedent = blocs[-1][1]
            joint = precedent + "\n" + corps
            if len(joint) <= REPONSE_MAX:
                blocs[-1] = (titre, joint)
                courant.clear()
                return
            coupe = joint.rfind(" ", 120, len(joint) - 120)
            if coupe < 120 or len(joint) - coupe > REPONSE_MAX:
                coupe = len(joint) - 121
            blocs[-1] = (titre, joint[:coupe].strip())
            corps = joint[coupe:].strip()
        if corps and (titre or blocs or corps.upper() != "CONCLUSIONS"):
            blocs.append((titre, corps))
        courant.clear()

    for brut in str(texte or "").replace("\r", "").split("\n"):
        ligne = re.sub(r"[ \t\xa0]+", " ", brut).strip()
        if not ligne:
            continue
        if len(ligne) <= 170 and TITRE.match(ligne) and not ligne.endswith((",", ";")):
            poser()
            titre = ligne
            continue
        while len(ligne) > REPONSE_MAX:
            coupe = max(ligne.rfind(". ", 0, REPONSE_MAX), ligne.rfind(" ; ", 0, REPONSE_MAX))
            coupe = coupe + 1 if coupe > 200 else ligne.rfind(" ", 0, REPONSE_MAX)
            if coupe <= 0:
                coupe = REPONSE_MAX
            poser()
            courant.append(ligne[:coupe].strip())
            poser()
            ligne = ligne[coupe:].strip()
        if sum(map(len, courant)) + len(courant) + len(ligne) > REPONSE_MAX:
            poser()
        if ligne:
            courant.append(ligne)
    poser()
    return blocs


def _paquets(lignes):
    """Listes de lignes regroupées sans dépasser la taille d'une réponse."""
    lot, taille = [], 0
    for x in lignes:
        x = x[:REPONSE_MAX]
        if lot and taille + len(x) + 1 > REPONSE_MAX:
            yield "\n".join(lot)
            lot, taille = [], 0
        lot.append(x)
        taille += len(x) + 1
    if lot:
        yield "\n".join(lot)


def _exemple(mid, source, nom, instruction, sortie):
    return dict(type="dossiers", source=source, dossier=mid, nom=nom, instruction=instruction, sortie=sortie)


def _faits(desk, mid):
    """(titre, jour, phrase complète) de chaque fait validé."""
    out = []
    for r in _lignes(
        desk,
        """SELECT title,content,event_date FROM legal_memory_records WHERE matter=? AND status IN ('validated','pinned')
        ORDER BY event_date,created,id""",
        (mid,),
    ):
        titre, corps, jour = _ligne(r[0]), _ligne(r[1]), _jour(r[2])
        texte = corps if not titre or titre.casefold() in corps.casefold() else "%s : %s" % (titre, corps)
        if texte:
            out.append((titre, jour, ("Le %s : %s" % (jour, texte)) if jour else texte))
    return out


def faits(desk, mid):
    return [x for _, _, x in _faits(desk, mid)]


def fiche(desk, mid, nom, enrichir=True):
    """Parties, faits validés et décisions d'un dossier, sous forme de questions et de réponses."""
    from .dossiers5697 import ROLES_PARTIES

    out, bref = [], []

    def ajouter(source, titre, question, reponse, rappel=True):
        # La réponse nomme le dossier : c'est ce qui empêche l'IA d'attribuer un fait à un autre dossier.
        ex = _exemple(mid, source + ":" + mid, titre, "Dossier %s. %s" % (nom, question), "Dossier %s. %s" % (nom, reponse))
        out.append(ex)
        if rappel:
            bref.append((ex, reponse))

    parties, par_role = [], {}
    for r in _lignes(desk, "SELECT nom,role,courriel FROM dossier_parties5697 WHERE dossier_id=? ORDER BY role,nom", (mid,)):
        libelle = ROLES_PARTIES.get(r[1], str(r[1]).replace("_", " "))
        qui = _ligne(r[0]) + ((", %s" % r[2]) if r[2] else "")
        parties.append("%s : %s" % (libelle, qui))
        par_role.setdefault((r[1], libelle), []).append(qui)
    for x in _paquets(parties):
        ajouter("parties", "Parties", "Qui sont les parties et leurs conseils ?", "Parties et conseils :\n" + x, rappel=False)
    for (role, libelle), liste in par_role.items():
        question = QUI[role][0] if role in QUI else "Qui a le rôle suivant : %s ?" % libelle.lower()
        ajouter("parties", "Parties", question, "%s : %s." % (libelle, " ; ".join(liste)[:REPONSE_MAX]))
    liste = _faits(desk, mid)
    for n, x in enumerate(_paquets([t for _, _, t in liste])):
        question = "Quels sont les faits établis ?" if not n else "Quels sont les autres faits établis (suite %d) ?" % n
        ajouter("faits", "Faits validés", question, "Faits établis :\n" + x, rappel=False)
    for titre, jour, texte in liste:
        if titre or jour:
            ajouter("faits", "Faits validés", "Que sait-on sur « %s » ?" % titre[:160] if titre else "Que s’est-il passé le %s ?" % jour, texte[:REPONSE_MAX])
    par_genre = {}
    for r in _lignes(
        desk, "SELECT kind,subject,text,motif FROM d51_cabinet_decisions WHERE matter=? AND status='active' ORDER BY created,id", (mid,)
    ):
        texte = _ligne(r[2]) + ((" Motif : " + _ligne(r[3])) if _ligne(r[3]) else "")
        par_genre.setdefault(r[0], []).append((_ligne(r[1]) + " : " if _ligne(r[1]) else "") + texte)
    for genre, textes in par_genre.items():
        question = DECISIONS.get(genre, "Quelles décisions le cabinet a-t-il prises (%s) ?" % str(genre).replace("_", " "))
        for x in _paquets(textes):
            ajouter("decisions", "Décisions du cabinet", question, "%s : %s" % (GENRES.get(genre, "Décision du cabinet"), x))
    if enrichir:
        _rappeler(bref)
    return out


def _rappeler(bref):
    """Chaque réponse courte se termine par le dossier en bref : si l'IA comprend mal la question, l'information est quand même sous les yeux."""
    lignes, taille = [], 0
    for _, reponse in bref:
        x = " ".join(reponse.split())
        if len(x) <= 300 and taille + len(x) + 3 <= RAPPEL_MAX:
            lignes.append("- " + x)
            taille += len(x) + 3
    if len(lignes) < 2:
        return
    for ex, _ in bref:
        if len(ex["sortie"]) + taille + 30 <= REPONSE_MAX:
            ex["sortie"] += "\n\nLe dossier en bref :\n" + "\n".join(lignes)


def nom_famille(nom):
    """« Ormeau » pour « Vasseline Ormeau » ou « ORMEAU Vasseline » ; vide pour une société ou un nom d'un seul mot."""
    mots = nom.split()
    if not 2 <= len(mots) <= 4 or mots[0].casefold() in SOCIETES or mots[0].isupper() and mots[-1].isupper():
        return ""
    capitales = [x for x in mots if x.isupper() and len(x) > 2]
    court = capitales[0] if capitales else mots[-1]
    return court if len(court) > 3 else ""


def appellations(desk):
    """Noms sous lesquels on parle d'un dossier, du plus complet au nom de famille seul. Un nom qui peut désigner deux dossiers n'est pas gardé."""
    from .common import load_matters, matter_display

    out = {}
    for m in load_matters(desk.c):
        nom = matter_display(m)
        morceaux = [x for x in re.split(r"\s+[-–—]\s+", nom) if not re.fullmatch(r"[\w./-]*\d[\w./-]*", x)]
        clients = [_ligne(r[0]) for r in _lignes(desk, "SELECT nom FROM dossier_parties5697 WHERE dossier_id=? AND role='client' ORDER BY nom", (m["id"],))]
        out[m["id"]] = [nom] + [x for x in [" - ".join(morceaux), _ligne(m.get("client_name")), *clients[:2]] if len(x) >= 3]
    mots = {mid: set(re.findall(r"\w+", " ".join(liste).casefold())) for mid, liste in out.items()}
    for mid, liste in out.items():
        for court in map(nom_famille, liste[1:]):
            if court and sum(court.casefold() in x for x in mots.values()) == 1:
                liste.append(court[:1] + court[1:].lower() if court.isupper() else court)
                break
    portes = {}
    for mid, liste in out.items():
        for x in {y.casefold() for y in liste}:
            portes.setdefault(x, set()).add(mid)
    return {mid: liste[:1] + list(dict.fromkeys(x for x in liste[1:] if len(portes[x.casefold()]) == 1 and x != liste[0])) for mid, liste in out.items()}


def fiche_a_lire(desk, mid, nom, question="", maximum=FICHE_MAX):
    """La fiche exacte du dossier, remise à l'IA avec la question (5.6.131) : parties, décisions du cabinet, puis faits validés. Trop longue,
    elle garde d'abord les lignes qui parlent de la question. '' si rien n'est enregistré."""
    lignes = [x["sortie"].replace("Dossier %s. " % nom, "", 1).strip() for x in fiche(desk, mid, nom, False)
              if not x["instruction"].endswith("Qui sont les parties et leurs conseils ?") and "Faits établis :\n" not in x["sortie"]]
    sans_titre = [t for titre, jour, t in _faits(desk, mid) if not (titre or jour)]
    lignes = list(dict.fromkeys(" ".join(x.split()) for x in lignes + sans_titre if x))
    if not lignes:
        return ""
    # Dit en clair ce qui manque : sinon l'IA donne la partie adverse quand on lui demande l'avocat adverse (mesuré).
    roles = {r[0] for r in _lignes(desk, "SELECT role FROM dossier_parties5697 WHERE dossier_id=?", (mid,))}
    manques = [texte for role, texte in MANQUES if role not in roles]
    maximum -= sum(len(x) + 3 for x in manques)
    if sum(len(x) + 3 for x in lignes) > maximum:
        cles = {x for x in re.findall(r"\w{4,}", str(question).casefold())}
        rang = sorted(range(len(lignes)), key=lambda i: (-sum(c in lignes[i].casefold() for c in cles), i))
        gardes, taille = set(), 0
        for i in rang:
            if taille + len(lignes[i]) + 3 <= maximum:
                gardes.add(i)
                taille += len(lignes[i]) + 3
        lignes = [x for i, x in enumerate(lignes) if i in gardes]
    return "Fiche du dossier %s :\n- %s" % (nom, "\n- ".join(lignes + manques))


def nommes(desk, question, caches=()):
    """Dossiers que la question désigne par un nom complet ou un nom de famille qui ne vise qu'eux ; jamais un dossier réservé."""
    def mots(s):
        return " %s " % " ".join(re.findall(r"\w+", unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().casefold()))

    demande, par_nom = mots(question), {}
    for mid, liste in appellations(desk).items():
        parties = [_ligne(r[0]) for r in _lignes(desk, "SELECT nom FROM dossier_parties5697 WHERE dossier_id=? AND role IN ('client','adverse')", (mid,))]
        for x in liste + parties + [nom_famille(y) for y in parties]:
            nom = mots(x)
            if len(nom.strip()) >= 4 and nom.strip() not in BANALS and nom in demande:
                par_nom.setdefault(nom, set()).add(mid)
    # Un nom porté par deux dossiers ne désigne aucun des deux ; le dossier désigné par le nom le plus long passe devant.
    trouves = {}
    for nom, mids in par_nom.items():
        if len(mids) == 1:
            mid = next(iter(mids))
            trouves[mid] = max(trouves.get(mid, 0), len(nom))
    return [mid for mid in sorted(trouves, key=lambda k: (-trouves[k], k)) if mid not in caches]


def questions(demande, noms_dossier):
    """La même demande posée de plusieurs manières, avec les différents noms du dossier ; ``demande`` seule si ce n'est pas une question de fiche."""
    debut = "Dossier %s. " % noms_dossier[0]
    if not demande.startswith(debut) or "\n" in demande:
        return [demande]
    q = demande[len(debut) :]
    m = re.fullmatch(r"Que sait-on sur « (.+) » \?", q)
    autre = AUTREMENT.get(q) or (m[1] + " ?" if m else q)
    autres = noms_dossier[1:] or noms_dossier[:1]
    return list(
        dict.fromkeys(
            [
                demande,
                "Dans l’affaire %s, %s" % (autres[0], q[:1].lower() + q[1:]),
                "Dossier %s. %s" % (autres[-1], autre),
                "%s Je parle du dossier %s." % (autre, autres[len(autres) // 2]),
                "%s pour %s ?" % (autre[:-2], autres[-1]) if autre.endswith(" ?") else "%s : %s" % (autres[-1], autre),
            ]
        )
    )


def _racine_locale(desk):
    racine = Path(str((desk.c.get("nextcloud") or {}).get("local_path") or ""))
    return racine.resolve() if racine.is_absolute() and racine.is_dir() else None


def fichiers(desk, mid):
    """Écrits du cabinet trouvés dans le dossier local : nom d'un écrit d'avocat, jamais une pièce ni une écriture adverse."""
    racine = _racine_locale(desk)
    from .common import load_matters

    m = next((x for x in load_matters(desk.c) if x["id"] == mid), None)
    if racine is None or not m or not str(m.get("path") or "").strip("/"):
        return []
    base = (racine / str(m["path"]).strip("/")).resolve()
    if not base.is_relative_to(racine) or not base.is_dir():
        return []
    out = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(racine).as_posix()
        local = p.relative_to(base).as_posix()
        if (
            p.suffix.lower() not in (".docx", ".pdf")
            or p.name.startswith((".", "~$"))
            or ADVERSE.search(local)
            or not ECRITS.search(p.stem)
            or not p.is_file()
            or p.is_symlink() or not p.resolve().is_relative_to(base)
        ):
            continue
        out.append((rel, p))
        if len(out) >= FICHIERS_MAX:
            break
    return out


def ecrits(desk, mid, nom, enrichir=True):
    """Passages des écrits du cabinet : documents relus dans AxiorHub, puis fichiers du dossier (un même contenu n'est appris qu'une fois)."""
    lus, vus = [], set()
    for x in E.collecter_livrables(desk, selection={mid}):
        lus.append((x["chemin"].lstrip("/"), x["nom"], x["sortie"]))
    connus = {c for c, _, _ in lus}
    for rel, p in fichiers(desk, mid):
        if rel in connus:
            continue
        try:
            brut = p.read_bytes() if p.stat().st_size < 20_000_000 else b""
        except OSError:
            continue
        texte = E.texte_livrable(p.name, brut)
        if texte.strip():
            lus.append((rel, p.stem, texte))
    contexte = ""
    for x in (faits(desk, mid) if enrichir else []):
        if len(contexte) + len(x) > CONTEXTE_MAX:
            break
        contexte += "\n- " + x
    out = []
    for chemin, titre_doc, texte in lus:
        if E._confidentiel(titre_doc + " " + chemin, texte):
            continue
        # Prélever sur tout l’acte, y compris les demandes finales. Les passages
        # écartés par le plafond restent disponibles pour un autre écrit.
        blocs = decouper(texte)
        rangs = range(len(blocs))
        if len(blocs) > PASSAGES_MAX:
            rangs = [round(i * (len(blocs)-1) / (PASSAGES_MAX-1)) for i in range(PASSAGES_MAX)]
        for idx in rangs:
            titre, passage = blocs[idx]
            cle = " ".join(passage.casefold().split())
            if cle in vus:
                continue
            vus.add(cle)
            demande = "Dossier %s. Rédige %s de « %s »." % (nom, "la partie « %s »" % titre[:160] if titre else "un passage", _ligne(titre_doc)[:120])
            if len(blocs) > 1:
                demande += " Passage %d sur %d." % (idx + 1, len(blocs))
            if contexte:
                demande += "\nFaits utiles :" + contexte
            ex = _exemple(mid, "ecrit:" + chemin, _ligne(titre_doc)[:120], demande, passage)
            ex["chemin"] = chemin
            out.append(ex)
    return out


def collecter(desk, selection, enrichir=True):
    connus = disponibles(desk)
    if not selection or not set(selection) <= connus.keys():
        raise Stop("dossiers")
    out = []
    for mid in sorted(selection):
        out += fiche(desk, mid, connus[mid], enrichir) + ecrits(desk, mid, connus[mid], enrichir)
    return out

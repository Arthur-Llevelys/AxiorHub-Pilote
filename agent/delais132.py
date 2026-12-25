"""Fiches procédurales locales. Aucune inscription à un calendrier.

``brut`` : opération arithmétique seule. ``calculer`` : date expliquée étape par étape selon la clé facultative ``calcul`` du module, complétée ou
remplacée par celle de la règle (``null`` retire un effet). Un module sans ``calcul`` garde le résultat brut. Clés de ``calcul`` :
``droit`` (pack des jours fériés), ``report`` (référence : le dernier jour fermé passe au jour ouvrable suivant), ``semaine`` (jours fermés,
0 = lundi ; samedi et dimanche par défaut), ``suspensions`` (périodes non comptées), ``sauf`` (procédures sans suspension : case à cocher),
``prorogation`` (délai né et terminé dans une période), ``terme_ferme`` (fin pendant des féries : n-ième jour utile suivant), ``courts``
(jours fermés non comptés jusqu'à ``max`` jours), ``francs``, ``avant`` (décompte à rebours depuis un événement), ``fin_annee`` (départ au
31 décembre), ``quantiemes`` (autre lecture du décompte en mois) et ``notes``. En cas de doute, la date la plus proche est retenue et le doute est dit.
"""

import calendar
import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path(__file__).parent / "data" / "delais132"


def verifier(ok):
    if not ok:
        raise ValueError("Fiche absente ou incorrecte")


def chaine(t, taille=600):
    return isinstance(t, str) and 0 < len(t.strip()) <= taille


UNITES = {
    "jours": "jours calendaires",
    "mois": "mois",
    "jours_habiles": "jours ouvrables",
    "semaines": "semaines",
    "annees": "années",
}
FACULTATIFS = ("calcul", "extrait", "source", "lue_le", "copie")


def adresse(url):
    return chaine(url) and url.startswith("https://") and urlsplit(url).hostname and not urlsplit(url).username


def verifier_periode(x):
    verifier(isinstance(x, dict) and chaine(x.get("nom"), 160))
    if set(x) == {"nom", "paques"}:
        verifier(isinstance(x["paques"], list) and len(x["paques"]) == 2)
        verifier(all(type(n) is int and -60 <= n <= 60 for n in x["paques"]) and x["paques"][0] <= x["paques"][1])
    else:
        verifier(set(x) == {"nom", "du", "au"})
        for k in ("du", "au"):
            verifier(isinstance(x[k], str) and re.fullmatch(r"\d{2}-\d{2}", x[k]) and date.fromisoformat("2028-" + x[k]))


def verifier_calcul(c):
    textes = ("report", "sauf", "francs", "avant", "fin_annee", "quantiemes", "texte_suspension")
    autres = ("droit", "semaine", "suspensions", "prorogation", "terme_ferme", "courts", "notes")
    verifier(isinstance(c, dict) and set(c) <= {*textes, *autres})
    c = {k: v for k, v in c.items() if v is not None}
    verifier(all(chaine(c[k], 300) for k in textes if k in c))
    verifier("droit" not in c or (isinstance(c["droit"], str) and re.fullmatch(r"[A-Z]{2}(?:-[A-Z]{2,3})?", c["droit"])))
    if "semaine" in c:
        verifier(isinstance(c["semaine"], list) and c["semaine"] and all(type(x) is int and 0 <= x <= 6 for x in c["semaine"]))
        verifier(len(set(c["semaine"])) <= 6)
    if "suspensions" in c:
        verifier(isinstance(c["suspensions"], list) and 1 <= len(c["suspensions"]) <= 10)
        for x in c["suspensions"]:
            verifier_periode(x)
    if "prorogation" in c:
        x = c["prorogation"]
        verifier(isinstance(x, dict) and set(x) == {"nom", "du", "au", "terme", "texte"} and chaine(x["texte"], 300))
        verifier_periode({k: x[k] for k in ("nom", "du", "au")})
        verifier_periode({"nom": x["nom"], "du": x["au"], "au": x["terme"]})
        verifier(x["du"] <= x["au"] < x["terme"])
    if "terme_ferme" in c:
        x = c["terme_ferme"]
        verifier(isinstance(x, dict) and set(x) == {"periodes", "jours", "texte"} and chaine(x["texte"], 300))
        verifier(type(x["jours"]) is int and 1 <= x["jours"] <= 10 and isinstance(x["periodes"], list) and 1 <= len(x["periodes"]) <= 10)
        for y in x["periodes"]:
            verifier_periode(y)
    if "courts" in c:
        x = c["courts"]
        verifier(isinstance(x, dict) and set(x) == {"max", "texte"} and chaine(x["texte"], 300))
        verifier(type(x["max"]) is int and 1 <= x["max"] <= 31)
    verifier(isinstance(c.get("notes", []), list) and len(c.get("notes", [])) <= 10 and all(chaine(x) for x in c.get("notes", [])))


def verifier_facultatifs(r):
    verifier("extrait" not in r or chaine(r["extrait"], 1600))
    verifier("source" not in r or adresse(r["source"]))
    if "lue_le" in r:
        verifier(isinstance(r["lue_le"], str) and date.fromisoformat(r["lue_le"]).isoformat() == r["lue_le"])
    verifier(r.get("copie", True) is True)
    if "calcul" in r:
        verifier_calcul(r["calcul"])


def module(p):
    verifier(not p.is_symlink() and p.stat().st_size <= 131072)
    raw = p.read_bytes()
    m = json.loads(raw)
    verifier(isinstance(m, dict) and set(m) - {"calcul"} == set("schema code nom edition statut sources controle regles".split()))
    verifier(re.fullmatch(r"[A-Z]{2}(?:-[A-Z0-9]{1,10}){0,2}", p.stem) and m["code"] == p.stem)
    verifier(
        type(m["schema"]) is int
        and m["schema"] == 1
        and m["statut"] == "simulation"
        and chaine(m["nom"])
        and chaine(m["controle"])
    )
    verifier(chaine(m["edition"]) and date.fromisoformat(m["edition"]).isoformat() == m["edition"])
    verifier(isinstance(m["sources"], list) and 1 <= len(m["sources"]) <= 10)
    for url in m["sources"]:
        verifier(adresse(url))
    if "calcul" in m:
        verifier_calcul(m["calcul"])
    verifier(isinstance(m["regles"], list) and 1 <= len(m["regles"]) <= 100)
    ids = set()
    for r in m["regles"]:
        verifier(isinstance(r, dict) and set(r) - set(FACULTATIFS) == set("id acte texte nombre unite depart".split()))
        verifier_facultatifs(r)
        verifier(all(chaine(r[k]) for k in ("acte", "texte", "depart", "id")))
        verifier(re.fullmatch("[a-z][a-z0-9_]{0,39}", r["id"]) and r["id"] not in ids)
        ids.add(r["id"])
        verifier(r["unite"] in UNITES and type(r["nombre"]) is int and 1 <= r["nombre"] <= 365)
    return m, hashlib.sha256(raw).hexdigest()


def catalogue(base=BASE):
    res = {}
    erreurs = []
    for p in sorted(base.glob("*.json")):
        try:
            m, version = module(p)
        except (ValueError, TypeError, OSError, RecursionError):
            erreurs.append(p.name)
            continue
        for r in m["regles"]:
            res[m["code"] + "/" + r["id"]] = (m, r, version)
    return res, erreurs


def brut(r, iso):
    """Opération arithmétique seule, sans report du terme ni suspension."""
    verifier(isinstance(iso, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", iso))
    d = date.fromisoformat(iso)
    verifier(1900 <= d.year <= 2100)
    if r["unite"] == "jours":
        return d + timedelta(days=r["nombre"])
    if r["unite"] == "semaines":
        return d + timedelta(days=7 * r["nombre"])
    if r["unite"] in ("mois", "annees"):
        y, b = divmod(d.year * 12 + d.month - 1 + r["nombre"] * (12 if r["unite"] == "annees" else 1), 12)
        return date(y, b + 1, min(d.day, calendar.monthrange(y, b + 1)[1]))
    return None


CAL = BASE.parent / "calendrier_es132.json"


def liste_dates(texte):
    verifier(isinstance(texte, str) and len(texte) <= 2400)
    return {date.fromisoformat(x) for x in re.split(r"[\s,;]+", texte.strip()) if x}


def periode_lec(d):
    """Jours inhábiles de l’article 130 LEC : août et du 24 décembre au 6 janvier."""
    return d.month == 8 or (d.month == 12 and d.day >= 24) or (d.month == 1 and d.day <= 6)


def ouvrables(origine, n, es=False, zone="", fermes="", ouverts=""):
    ajout, exception = liste_dates(fermes), liste_dates(ouverts)
    verifier(not ajout.intersection(exception))
    cal = json.loads(CAL.read_bytes()) if es and CAL.is_file() else {}
    if zone:
        verifier(es and zone in {x for pays in cal.values() for x in pays})
    exclus = []
    d = origine
    manque = set()
    while n:
        d += timedelta(days=1)
        raison = "week-end" if d.weekday() >= 5 else ""
        if es:
            if periode_lec(d):
                raison = "période LEC 130"
            an = cal.get(str(d.year), {})
            if not an or (zone and zone not in an):
                manque.add(d.year)
            elif d.isoformat() in an[zone] if zone else all(d.isoformat() in jours for jours in an.values()):
                raison = "férié BOE"
        if d in ajout:
            raison = "fermeture ajoutée"
        if d in exception:
            raison = ""
        if raison:
            exclus.append(d.isoformat() + " · " + raison)
        else:
            n -= 1
    return d, exclus, sorted(manque)


MENTION = "Règle lue à la source le %s, non relue par un avocat du pays : à vérifier"
MENTION_COPIE = "Règle lue le %s dans une copie du texte officiel, non relue par un avocat du pays : à vérifier sur le site officiel"


def mention(m, r):
    """``copie`` : le site officiel n’a pas été lu en direct (accès refusé ou base juridique intermédiaire) ; l’écran le dit."""
    return (MENTION_COPIE if r.get("copie") else MENTION) % fr(date.fromisoformat(r.get("lue_le") or m["edition"]))


JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def fr(d):
    return d.strftime("%d/%m/%Y")


def reglage(m, r):
    """Réglage de calcul de la règle : celui du module, complété ou remplacé par celui de la règle ; vide si le module n’en a pas."""
    return {k: v for k, v in {**(m.get("calcul") or {}), **(r.get("calcul") or {})}.items() if v is not None}


def sources_regle(m, r):
    return list(dict.fromkeys(([r["source"]] if r.get("source") else []) + m["sources"]))[:10]


def en_vigueur(desk, cle, fiches=None):
    """Règle appliquée dans ce cabinet : (module, règle, version locale, version du module). Une correction ancienne reçoit le réglage de
    calcul du module d’origine, sinon elle perdrait les reports et les suspensions."""
    fiches = catalogue()[0] if fiches is None else fiches
    verifier(cle in fiches)
    m0, r0, base = fiches[cle]
    hist = historique(desk.db, cle) if desk is not None else []
    if not hist:
        return m0, r0, 0, base
    return (*completer(*json.loads(hist[0][4]), m0, r0), hist[0][0], base)


def completer(m, r, m0, r0):
    return (
        {**{k: m0[k] for k in ("calcul",) if k in m0}, **m},
        {**{k: r0[k] for k in FACULTATIFS if k in r0}, **r},
    )


def bornes(x, annee):
    """Premier et dernier jours d’une période pour l’année où elle commence."""
    if "paques" in x:
        from .deadlines450 import easter

        return tuple(easter(annee) + timedelta(days=n) for n in x["paques"])
    du, au = (date.fromisoformat("%d-%s" % (annee + (k == "au" and x["au"] < x["du"]), x[k])) for k in ("du", "au"))
    return du, au


def dans(periodes, d):
    """Période qui contient le jour ``d`` : (nom, début, fin), sinon None."""
    for x in periodes:
        for annee in (d.year - 1, d.year):
            du, au = bornes(x, annee)
            if du <= d <= au:
                return x["nom"], du, au
    return None


class Fermes:
    """Jours fermés : fin de semaine, fêtes du pack (avec la région), fermetures et ouvertures saisies."""

    def __init__(self, desk, droit, region, semaine, fermes, ouverts):
        self.desk, self.droit, self.region = desk, droit, region
        self.semaine = tuple(semaine)
        self.ajout, self.exception = fermes, ouverts
        self.annees = {}
        self.vides = set()

    def fetes(self, annee, region=None):
        region = self.region if region is None else region
        if (annee, region) not in self.annees:
            from . import packs56121

            jours = {}
            # Quand le samedi compte (loi d’interprétation canadienne), la fête n’est pas déplacée : seule sa date est fermée.
            cle = "observe" if 5 in self.semaine else "date"
            for a in (annee - 1, annee):   # une fête de fin d’année peut être chômée l’année suivante
                liste = packs56121.feries(self.droit, a, self.desk, region) if self.droit else []
                if self.droit and not liste:
                    self.vides.add(a)
                for x in liste:
                    if x[cle] and x[cle][:4] == str(annee):
                        jours.setdefault(date.fromisoformat(x[cle]), x["nom"])
            self.annees[annee, region] = jours
        return self.annees[annee, region]

    def raison(self, d):
        if d in self.exception:
            return ""
        if d in self.ajout:
            return "fermeture ajoutée"
        if self.droit == "ES" and periode_lec(d):
            return "période LEC 130"
        if d.weekday() in self.semaine:
            return JOURS[d.weekday()]
        return self.fetes(d.year).get(d, "")


def calculer(desk, cle, date_depart, region="", options=None):
    """Date calculée et expliquée. ``options`` : ``suspension`` (False : procédure sans suspension), ``fermes`` et ``ouverts`` (dates)."""
    m, r, seq, _ = en_vigueur(desk, cle)
    return calcul(desk, m, r, date_depart, region, options, seq)


def calcul(desk, m, r, date_depart, region="", options=None, seq=0):
    options = options or {}
    ajout, exception = liste_dates(options.get("fermes") or ""), liste_dates(options.get("ouverts") or "")
    verifier(not ajout.intersection(exception))
    c = reglage(m, r)
    n, unite = r["nombre"], r["unite"]
    brute = brut(dict(r, unite="jours") if unite == "jours_habiles" else r, date_depart)
    origine = date.fromisoformat(date_depart)
    lue = r.get("lue_le") or m["edition"]
    res = {"date_brute": brute.isoformat(), "date": brute.isoformat(), "source": sources_regle(m, r)[0], "lue_le": lue, "ecartes": []}
    etapes = ["Départ le %s, jour non compté · %d %s · terme brut le %s" % (fr(origine), n, UNITES[unite], fr(brute))]
    notes = [mention(m, r)] if c else []
    if seq:
        notes.append("Règle corrigée par le cabinet, version %d" % seq)
    notes.append(m["controle"])
    if not c and unite != "jours_habiles":
        etapes.append("Calcul brut sans report, fête, suspension, fuseau ni heure limite.")
        return dict(res, etapes=etapes, a_verifier=notes)
    notes += c.get("notes", [])
    droit = c.get("droit", m["code"]) if c else ""
    regions, region = {}, str(region or "").strip()[:80]
    if droit:
        from . import packs56121

        regions = packs56121.regions(droit, desk)
    inconnue = bool(region) and region not in regions
    if inconnue:
        notes.append("Région inconnue : seuls les jours fériés nationaux sont comptés")
        region = ""
    elif regions and not region:
        notes.append("Région non précisée : seuls les jours fériés nationaux sont comptés")
    elif region and regions[region]["note"]:
        notes.append(regions[region]["note"])
    f = Fermes(desk, droit, region, c.get("semaine", (5, 6)), ajout, exception)
    ecartes = res["ecartes"]

    def ouvrir(d, pas=1):
        while f.raison(d):
            d += timedelta(days=pas)
        return d

    def avancer(d, nombre, pas=1):
        """``nombre`` jours ouvrables comptés à partir du lendemain (ou de la veille)."""
        while nombre:
            d += timedelta(days=pas)
            raison = f.raison(d)
            if raison:
                ecartes.append(d.isoformat() + " · " + raison)
            else:
                nombre -= 1
        return d

    if c.get("fin_annee"):
        origine = date(origine.year, 12, 31)
        etapes.append("Le délai part de la fin de l’année, le %s · %s" % (fr(origine), c["fin_annee"]))
    d = brut(dict(r, unite="jours") if unite == "jours_habiles" else r, origine.isoformat())
    court = c.get("courts") if unite == "jours" and n <= (c.get("courts") or {}).get("max", 0) else None
    suspensions = c.get("suspensions") or []
    if suspensions and options.get("suspension") is False:
        etapes.append("Procédure indiquée sans suspension · " + c.get("sauf", c.get("texte_suspension", "")))
        suspensions = []
    if suspensions and unite != "jours":
        notes.append("Suspension non calculée : elle ne s’applique ici qu’à un délai en jours")
        suspensions = []
    if c.get("avant"):
        # n jours francs entre l’acte et l’événement : ni l’un ni l’autre n’est compté.
        d = avancer(origine, n, -1) if court else origine - timedelta(days=n)
        d -= timedelta(days=1)
        etapes[0] = "Décompte à rebours depuis l’événement du %s · %d jours francs" % (fr(origine), n)
        res["date_brute"] = (origine - timedelta(days=n + 1)).isoformat()
        if court:
            etapes.append("Délai court : jours fermés non comptés · %d jours écartés · %s" % (len(ecartes), court["texte"]))
        fin = ouvrir(d, -1)
        if fin != d:
            etapes.append("Le %s est fermé · %s · avancé au %s" % (fr(d), f.raison(d), fr(fin)))
            notes.append("Dernier jour fermé avant l’événement : la date a été avancée par prudence")
        etapes.append("Au plus tard le %s · %s" % (fr(fin), c["avant"]))
        return dict(res, date=fin.isoformat(), etapes=etapes, a_verifier=notes)
    if unite == "jours_habiles":
        if droit == "ES":
            _, _, manque = ouvrables(origine, n, True, region, options.get("fermes") or "", options.get("ouverts") or "")
            supplement = {j for a in manque for j in f.fetes(a, "")} - exception
            d, liste, manque = ouvrables(origine, n, True, region, " ".join(map(str, sorted(ajout | supplement))), options.get("ouverts") or "")
            ecartes += liste
            if manque:
                notes.append("Calendrier du BOE absent pour %s : fêtes nationales seules, estimation partielle" % ", ".join(map(str, manque)))
        elif droit:
            d = avancer(origine, n)
        else:
            d, liste, _ = ouvrables(origine, n, False, "", options.get("fermes") or "", options.get("ouverts") or "")
            ecartes += liste
        etapes.append("Seuls les jours ouvrables sont comptés · %d jours écartés · %s" % (len(ecartes), c.get("report", r["texte"])))
    elif court:
        d = avancer(origine, n)
        etapes.append("Délai court : jours fermés non comptés · %d jours écartés · %s" % (len(ecartes), court["texte"]))
    elif suspensions:
        d, reste, vues = origine, n, {}
        while reste:
            d += timedelta(days=1)
            x = dans(suspensions, d)
            if x:
                vues[x] = vues.get(x, 0) + 1
            else:
                reste -= 1
        for (nom, du, au), k in vues.items():
            etapes.append("Suspension du %s au %s · %d jours non comptés · %s · %s" % (fr(du), fr(au), k, nom, c.get("texte_suspension", "")))
    if c.get("francs"):
        d += timedelta(days=1)
        etapes.append("Jours francs : le jour de l’échéance n’est pas compté · le %s · %s" % (fr(d), c["francs"]))
    if c.get("quantiemes") and unite in ("mois", "annees"):
        autre = brut(r, (origine + timedelta(days=1)).isoformat()) - timedelta(days=1)
        if autre > d:
            notes.append("Autre lecture du décompte en mois, le %s · date la plus proche retenue · %s" % (fr(autre), c["quantiemes"]))

    def reporter(d):
        fin = ouvrir(d)
        if fin != d:
            etapes.append("Le %s est fermé · %s · reporté au %s · %s" % (fr(d), f.raison(d), fr(fin), c["report"]))
        return fin

    ferme = dans(c["terme_ferme"]["periodes"], d) if c.get("terme_ferme") else None
    if ferme:
        d = avancer(ferme[2], c["terme_ferme"]["jours"])
        etapes.append("Terme pendant les féries · %s · prolongé au %s · %s" % (ferme[0], fr(d), c["terme_ferme"]["texte"]))
        ecartes.clear()
    elif c.get("report"):
        avant = d
        d = reporter(d)
        x = c.get("prorogation")
        if x:
            du, au = bornes(x, origine.year)
            if du <= origine and d <= au:
                d = date.fromisoformat("%d-%s" % (origine.year, x["terme"]))
                etapes.append("Délai commencé et terminé pendant une période protégée · %s · prorogé au %s · %s" % (x["nom"], fr(d), x["texte"]))
                d = reporter(d)
            elif avant <= au and (du <= origine or origine == du - timedelta(days=1)):
                notes.append("Prorogation écartée par prudence, départ ou terme en limite de période · %s · %s" % (x["nom"], x["texte"]))
        if suspensions and dans(suspensions, d):
            notes.append("Le jour reporté tombe pendant une suspension : date la plus proche retenue")
        if d == avant and unite != "jours_habiles":
            etapes.append("Le %s est un jour ouvrable : aucun report" % fr(d))
    elif c and f.raison(d):
        notes.append("Le terme tombe un jour fermé · %s · aucun report appliqué, par prudence" % f.raison(d))
    if regions and not region:
        ailleurs = [v["nom"] for k, v in regions.items() if droit != "ES" and d in f.fetes(d.year, k) and d not in f.fetes(d.year, "")]
        if ailleurs:
            notes.append("Le %s est férié dans certaines régions · %s" % (fr(d), ", ".join(ailleurs)))
    if f.vides:
        notes.append("Jours fériés indisponibles : seules les fins de semaine sont comptées")
    return dict(res, date=d.isoformat(), etapes=etapes, a_verifier=notes)


def historique(db, cle):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='regles132'").fetchone():
        return []
    return db.execute(
        "SELECT seq,auteur,stamp,motif,contenu,base FROM regles132 WHERE cle=? ORDER BY seq DESC", (cle,)
    ).fetchall()


def garder(db, cle, seq, owner, motif, m, r, base):
    verifier(chaine(motif, 240))
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS regles132(
            cle TEXT NOT NULL, seq INTEGER NOT NULL, auteur TEXT NOT NULL, stamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            motif TEXT NOT NULL, contenu TEXT NOT NULL, base TEXT NOT NULL, PRIMARY KEY(cle,seq))""")
        db.execute(
            "INSERT INTO regles132(cle,seq,auteur,motif,contenu,base) VALUES(?,?,?,?,?,?)",
            (cle, seq + 1, owner, motif, json.dumps([m, r], ensure_ascii=False), base),
        )


def corriger(m, r, data):
    r = dict(r)
    for k in ("texte", "acte", "depart"):
        r[k] = data.get(k, "").strip()
        verifier(chaine(r[k]))
    v = data.get("nombre", "")
    verifier(re.fullmatch(r"[1-9][0-9]{0,2}", v) and int(v) <= 365 and data.get("unite") in UNITES)
    r.update(nombre=int(v), unite=data["unite"])
    sources = [x.strip() for x in data.get("sources", "").splitlines() if x.strip()]
    verifier(1 <= len(sources) <= 10 and chaine(data.get("controle")))
    for url in sources:
        verifier(adresse(url))
    if "source" in r:
        r["source"] = sources[0]
    return dict(m, controle=data["controle"].strip(), sources=sources, regles=[r]), r


ACTIONS = ("delai132", "modifier132", "restaurer132", "garder132", "retirer132", "relier133", "deplacer133", "garderdate133", "revoir133", "annuler133")


def formulaire(desk, owner, prefix, csrf, data):
    from . import agenda133, impact132, pieces131
    from .parcours132 import select
    from .atelier129 import bouton, e, hidden

    fiches, erreurs = catalogue()
    action = data.get("faire")
    cle = data.get("fiche", "") if action in ACTIONS else ""
    noms = {k: m["nom"] + " · " + r["acte"] for k, (m, r, _) in fiches.items()}
    if (
        desk is not None
        and desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='regles132'").fetchone()
    ):
        for k, raw in desk.db.execute(
            "SELECT a.cle,a.contenu FROM regles132 a JOIN (SELECT cle,max(seq) n FROM regles132 GROUP BY cle) b ON a.cle=b.cle AND a.seq=b.n"
        ):
            if k in noms:
                _, rr = json.loads(raw)
                noms[k] = fiches[k][0]["nom"] + " · " + rr["acte"]
    out = [
        "<h2>Délais indicatifs</h2><p>Choisissez la procédure du tribunal indépendamment de la loi du contrat. Aucun visa extérieur ni ajout automatique à l’agenda.</p>"
    ]
    if erreurs:
        out.append('<p role="alert">Modules invalides ignorés · ' + e(", ".join(erreurs)) + "</p>")
    if cle:
        verifier(cle in fiches)
        m0, r0, base = fiches[cle]
        hist = historique(desk.db, cle)
        seq = hist[0][0] if hist else 0
        m, r = completer(*json.loads(hist[0][4]), m0, r0) if seq else (m0, r0)
        rev = cle + "@" + base + "." + str(seq)
        if action == "retirer132":
            impact132.retirer(desk, owner, data.get("calcul", ""))
            out.append('<p role="status">Ce calcul n’est plus suivi.</p>')
        elif action in agenda133.ACTIONS:
            out.append(agenda133.agir(desk, owner, action, data))   # la date affichée est vérifiée, pas la version de la fiche
        elif action != "delai132" or "origine" in data or "rev" in data:
            verifier(data.get("rev") == rev)
        if action == "garder132":
            options = {k: data.get(k, "") for k in ("fermes", "ouverts")}
            options["suspension"] = data.get("sans_suspension") != "1"
            impact132.garder(desk, owner, data.get("affaire", ""), cle, data.get("origine", ""), data.get("zone", ""), options, data.get("date", ""))
            out.append('<p role="status">Calcul gardé dans le dossier. Rien n’est inscrit à l’agenda.</p>')
        simule = action == "modifier132" and data.get("simuler") == "1"
        if simule:
            m, r = corriger(m, r, data)
            out.append('<p role="status">Simulation : rien n’est enregistré.</p>' + impact132.touches_html(desk, owner, prefix, cle, m, r, seq, simulation=True))
        elif action in ("modifier132", "restaurer132"):
            if action == "modifier132":
                m, r = corriger(m, r, data)
                motif = data.get("motif", "").strip() or "Correction du cabinet"
            else:
                choix = {"0": (m0, r0), **{str(row[0]): json.loads(row[4]) for row in hist[1:]}}
                verifier(data.get("retour") in choix)
                m, r = completer(*choix[data["retour"]], m0, r0)
                motif = "Restauration de la version " + data["retour"]
            garder(desk.db, cle, seq, owner, motif, m, r, base)
            hist = historique(desk.db, cle)
            seq += 1
            rev = cle + "@" + base + "." + str(seq)
            noms[cle] = m["nom"] + " · " + r["acte"]
            out.append('<p role="status">Règle enregistrée dans ce cabinet. Les calculs antérieurs restent inchangés.</p>')
            out.append(impact132.touches_html(desk, owner, prefix, cle, m, r, seq, csrf=csrf))
        else:   # un calcul touché et pas encore décidé reste visible à chaque lecture de la règle
            out.append(impact132.touches_html(desk, owner, prefix, cle, m, r, seq, csrf=csrf, discret=True))
    out.append(bouton(prefix, csrf, "delai132", "Lire la règle", select("fiche", "Tribunal et acte", noms, cle)))
    if not cle:
        verifier(action not in ACTIONS)
        return "".join(out)
    info = "version du cabinet " + str(seq) if seq else "fiche fournie"
    regle = reglage(m, r)
    out.append(
        "<h3>"
        + e(noms[cle])
        + "</h3><p>"
        + e(r["texte"] + " · " + str(r["nombre"]) + " " + UNITES[r["unite"]])
        + "</p><p>Départ · "
        + e(r["depart"])
        + "</p><p>"
        + e(m["controle"])
        + "</p>"
    )
    if r.get("extrait"):
        out.append('<p>' + ("Texte lu dans une copie" if r.get("copie") else "Texte lu à la source") + '</p><blockquote translate="no">' + e(r["extrait"]) + "</blockquote>")
    if regle:
        out.append('<p role="note">' + e(mention(m, r)) + "</p>")
    out.append(
        "<p>Base du "
        + e(m["edition"])
        + " · "
        + info
        + " · "
        + " ".join(
            '<a rel="noopener noreferrer" target="_blank" href="' + e(url) + '">Source ' + str(i) + "</a>"
            for i, url in enumerate(sources_regle(m, r), 1)
        )
        + "</p>"
    )
    if hist and hist[0][5] != base:
        out.append("<p>Le module a changé. Votre règle locale reste prioritaire. Comparez les versions ci-dessous.</p>")
    idem = hidden("fiche", cle) + hidden("rev", rev)
    orig = data.get("origine", "") if action == "delai132" else ""
    s = idem + '<label>Date de départ<input required name="origine" type="date" value="' + e(orig) + '"></label>'
    zone = data.get("zone", "")
    saisie = r["unite"] == "jours_habiles" or regle.get("report") or regle.get("courts")
    if regle:
        from . import packs56121

        opts = {k: v["nom"] for k, v in packs56121.regions(regle.get("droit", m["code"]), desk).items()}
        if opts and saisie:
            s += select("zone", "Territoire facultatif · à défaut, seulement les jours communs", opts, zone).replace(
                "<select required", "<select"
            )
        if regle.get("suspensions") and regle.get("sauf"):
            s += (
                '<label><input type="checkbox" name="sans_suspension" value="1"'
                + (" checked" if data.get("sans_suspension") == "1" else "")
                + "> Procédure sans suspension des délais · "
                + e(regle["sauf"])
                + "</label>"
            )
    if saisie:
        for key, label in (("fermes", "Fermetures locales à ajouter"), ("ouverts", "Jours exceptionnellement ouverts")):
            s += (
                "<label>"
                + label
                + ' · AAAA-MM-JJ séparés par des espaces<textarea name="'
                + key
                + '" maxlength="2400">'
                + e(data.get(key, ""))
                + "</textarea></label>"
            )
    out.append(bouton(prefix, csrf, "delai132", "Calculer une date indicative", s))
    if action == "delai132" and "origine" in data:
        options = {k: data.get(k, "") for k in ("fermes", "ouverts")}
        options["suspension"] = data.get("sans_suspension") != "1"
        x = calcul(desk, m, r, orig, zone, options, seq)
        if regle:
            limite = "Vérifier l’heure limite et la fermeture du greffe."
        elif r["unite"] == "jours_habiles":
            limite = "Exclusions indiquées uniquement. Vérifier les exceptions et l’heure du greffe."
        else:
            limite = "Calcul brut sans report, fête, suspension, fuseau ni heure limite."
        out.append(
            '<p role="status"><strong>Date indicative · '
            + fr(date.fromisoformat(orig))
            + " → "
            + fr(date.fromisoformat(x["date"]))
            + "</strong> · "
            + limite
            + "</p>"
        )
        if regle:
            out.append("<h4>Étapes du calcul</h4><ol>" + "".join("<li>" + e(t) + "</li>" for t in x["etapes"]) + "</ol>")
        if x["ecartes"]:
            out.append(
                "<details><summary>Jours écartés ("
                + str(len(x["ecartes"]))
                + ")</summary>"
                + e(" • ".join(x["ecartes"]))
                + "</details>"
            )
        if regle:
            out.append("<h4>À vérifier</h4><ul>" + "".join("<li>" + e(t) + "</li>" for t in x["a_verifier"]) + "</ul>")
        dossiers = pieces131.autorises(desk, owner)
        if dossiers:
            repris = {k: data.get(k, "") for k in ("origine", "zone", "fermes", "ouverts", "sans_suspension")}
            out.append(
                "<details><summary>Garder ce calcul dans un dossier</summary><p>Si la règle change un jour, ce dossier sera signalé. Rien n’est inscrit à l’agenda.</p>"
                + bouton(
                    prefix,
                    csrf,
                    "garder132",
                    "Garder ce calcul",
                    idem + "".join(hidden(k, v) for k, v in repris.items()) + hidden("date", x["date"]) + select("affaire", "Dossier", dossiers),
                )
                + "</details>"
            )
    out.append(impact132.suivis_html(desk, owner, prefix, csrf, cle))
    out.append(agenda133.recus_html(desk, owner, prefix, csrf, cle))

    def champ(key, label, t):
        return "<label>" + label + '<textarea required name="' + key + '" maxlength="600">' + e(t) + "</textarea></label>"

    c = idem + champ("acte", "Acte et portée", r["acte"]) + champ("texte", "Référence juridique", r["texte"])
    c += (
        '<label>Durée<input required type="number" min="1" max="365" name="nombre" value="'
        + str(r["nombre"])
        + '"></label>'
        + select("unite", "Unité", UNITES, r["unite"])
    )
    c += champ("depart", "Point de départ", r["depart"]) + champ(
        "controle", "Exceptions et points à contrôler", m["controle"]
    )
    c += (
        '<label>Sources HTTPS, une par ligne<textarea required name="sources">'
        + e("\n".join(sources_regle(m, r)))
        + '</textarea></label><label>Motif facultatif<input name="motif" maxlength="240"></label>'
        + '<label><input type="checkbox" name="simuler" value="1"> Voir d’abord les dossiers touchés, sans enregistrer</label>'
    )
    out.append(
        "<details" + (" open" if simule else "") + "><summary>Corriger cette règle</summary><p>La correction concerne ce seul acte, pour ce cabinet. Les textes explicatifs ne modifient pas l’algorithme.</p>"
        + bouton(prefix, csrf, "modifier132", "Enregistrer pour le cabinet", c)
        + "</details>"
    )
    if hist:
        out.append("<details><summary>Historique et restauration</summary>")
        for num, auteur, stamp, motif, raw, _ in [
            *hist,
            (0, "Module", m0["edition"], "Original fourni", json.dumps([m0, r0]), base),
        ]:
            om, orr = json.loads(raw)
            out.append(
                "<details><summary>"
                + e(f"v{num} · {stamp} UTC · {auteur} · {motif}")
                + "</summary><p>"
                + e(
                    " · ".join(
                        [
                            orr["acte"],
                            orr["texte"],
                            str(orr["nombre"]),
                            UNITES[orr["unite"]],
                            orr["depart"],
                            om["controle"],
                            *om["sources"],
                        ]
                    )
                )
                + "</p>"
            )
            if num != seq:
                out.append(
                    bouton(prefix, csrf, "restaurer132", "Restaurer cette version", idem + hidden("retour", str(num)))
                )
            out.append("</details>")
        out.append("</details>")
    return "".join(out)

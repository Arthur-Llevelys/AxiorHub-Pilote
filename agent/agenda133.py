"""5.6.133 (lot AGD) : corriger l'agenda quand un délai gardé change de date.

- Un calcul gardé peut être relié, par un geste de l'avocat, à un événement qui existe déjà dans l'agenda d'AxiorHub. Rien n'est créé tout seul.
- Quand la règle change, chaque calcul touché porte quatre choix : mettre à jour l'événement relié, garder la date, à revoir, relier.
- « Mettre à jour » n'est offert que pour un événement isolé, resté tel qu'il était quand il a été relié. Série, audience, date passée, événement
  déplacé à la main ou copié vers un autre agenda : « À revoir », avec le motif.
- Les tâches du dossier ne bougent jamais. Chaque décision est datée ; une mise à jour s'annule tant que l'événement n'a pas été retouché."""
from datetime import date, datetime
import json
import uuid

from .common import Stop

SCHEMA = """CREATE TABLE IF NOT EXISTS liens133(calcul TEXT PRIMARY KEY, matter TEXT NOT NULL, evenement TEXT NOT NULL, debut TEXT NOT NULL,
  jour TEXT NOT NULL, par TEXT NOT NULL, cree TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS liens133_evenement ON liens133(evenement);
CREATE TABLE IF NOT EXISTS decisions133(id TEXT PRIMARY KEY, matter TEXT NOT NULL, calcul TEXT NOT NULL, cle TEXT NOT NULL,
  choix TEXT NOT NULL CHECK(choix IN ('deplacer','garder','revoir')), evenement TEXT NOT NULL DEFAULT '', ancienne TEXT NOT NULL,
  nouvelle TEXT NOT NULL, avant TEXT NOT NULL DEFAULT '{}', version TEXT NOT NULL DEFAULT '', seq INTEGER NOT NULL DEFAULT 0,
  par TEXT NOT NULL, cree TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, annule TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS decisions133_calcul ON decisions133(calcul, cree)"""
MOTIFS = {
    "absent": "l’événement relié n’existe plus",
    "annule": "l’événement relié est annulé",
    "serie": "l’événement fait partie d’une série",
    "audience": "une audience ne se déplace pas ainsi",
    "distant": "l’événement est copié vers un autre agenda",
    "deplace": "l’événement a été déplacé depuis qu’il a été relié",
    "passe": "l’ancienne ou la nouvelle date est passée",
    "calcul": "la nouvelle date est à calculer à la main",
}
LISTE = 50   # événements proposés pour un dossier


def _schema(desk):
    from . import agenda5697

    agenda5697.schema(desk)
    if not _present(desk):
        with desk.db:
            for ordre in SCHEMA.split(";"):
                desk.db.execute(ordre)


def _present(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decisions133'").fetchone())


def _local(desk, iso):
    from .agenda5634 import _tz

    return datetime.fromisoformat(iso).astimezone(_tz(desk))


def _evenement(desk, ident):
    row = desk.db.execute("SELECT * FROM agenda5634 WHERE id=?", (ident,)).fetchone()
    return dict(row) if row else None


def _calcul(desk, owner, ident):
    """Calcul suivi d'un dossier ouvert à cette personne ; réponse neutre sinon."""
    from . import impact132, pieces131

    row = None
    if impact132._present(desk.db):
        row = desk.db.execute("SELECT %s FROM calculs132 WHERE id=? AND retire=''" % ",".join(impact132.CHAMPS), (str(ident or ""),)).fetchone()
    if not row or row[1] not in pieces131.autorises(desk, owner):
        raise Stop("refus")
    return dict(zip(impact132.CHAMPS, row))


def obstacle(desk, ev, nouvelle="", lien=None, aujourdhui=None):
    """Motif qui interdit le déplacement automatique, ou ''. Vérifié à l'affichage puis à nouveau dans l'écriture."""
    if not ev:
        return "absent"
    if ev["status"] != "actif":
        return "annule"
    if ev["recurrence_id"]:
        return "serie"
    if ev["kind"] == "audience":
        return "audience"
    if ev["calendar_scope"] != "personal_local" or ev["copy_policy"] != "none":
        return "distant"
    if lien and ev["starts"] != lien["debut"]:
        return "deplace"
    jour = _local(desk, ev["starts"]).date()
    present = aujourdhui or datetime.now(_local(desk, ev["starts"]).tzinfo).date()
    if jour < present or (nouvelle and date.fromisoformat(nouvelle) < present):
        return "passe"
    return ""


def lien_de(desk, calcul):
    row = desk.db.execute("SELECT evenement,debut,jour FROM liens133 WHERE calcul=?", (calcul,)).fetchone() if _present(desk) else None
    return dict(zip(("evenement", "debut", "jour"), row)) if row else None


def proposes(desk, x):
    """Événements isolés du dossier, à la date gardée d'abord ; ceux qui sont déjà reliés ne reviennent pas."""
    pris = {r[0] for r in desk.db.execute("SELECT evenement FROM liens133")} if _present(desk) else set()
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agenda5634'").fetchone():
        return []
    rows = [dict(r) for r in desk.db.execute("SELECT * FROM agenda5634 WHERE matter=? AND status='actif' ORDER BY starts DESC LIMIT 500", (x["matter"],))]
    bons = [r for r in rows if r["id"] not in pris and not obstacle(desk, r)]
    bons.sort(key=lambda r: (abs((_local(desk, r["starts"]).date() - date.fromisoformat(x["date"])).days), r["starts"]))
    return bons[:LISTE]


def relier(desk, owner, calcul, evenement):
    x = _calcul(desk, owner, calcul)
    _schema(desk)
    ev = _evenement(desk, str(evenement or ""))
    if not ev or ev["matter"] != x["matter"]:
        raise Stop("refus")
    if obstacle(desk, ev):
        raise Stop("selection")
    if desk.db.execute("SELECT 1 FROM liens133 WHERE evenement=? AND calcul<>?", (ev["id"], calcul)).fetchone():
        raise Stop("selection")
    with desk.db:
        desk.db.execute("INSERT OR REPLACE INTO liens133(calcul,matter,evenement,debut,jour,par) VALUES(?,?,?,?,?,?)",
                        (calcul, x["matter"], ev["id"], ev["starts"], _local(desk, ev["starts"]).date().isoformat(), str(owner)[:120]))
    desk.audit("delai133_relie", {"calcul": calcul, "evenement": ev["id"], "matter": x["matter"]})


def _deplace(desk, ev, ancienne, nouvelle):
    """(début, fin, journée) : même heure locale et même durée ; l'écart entre l'événement et l'échéance est gardé."""
    from .agenda5697 import instant

    a, b = _local(desk, ev["starts"]), _local(desk, ev["ends"])
    ecart = date.fromisoformat(nouvelle) - date.fromisoformat(ancienne)
    debut = instant(a.replace(tzinfo=None) + ecart, a.tzinfo)
    if ev["all_day"]:
        return debut, instant(b.replace(tzinfo=None) + ecart, b.tzinfo), True
    return debut, debut + (datetime.fromisoformat(ev["ends"]) - datetime.fromisoformat(ev["starts"])), False


def decider(desk, owner, calcul, choix, attendu, aujourdhui=None):
    """``attendu`` : nouvelle date que l'avocat a sous les yeux. Si la règle a encore changé, rien n'est écrit."""
    from . import agenda5634, delais132 as D

    if choix not in ("deplacer", "garder", "revoir"):
        raise Stop("selection")
    _calcul(desk, owner, calcul)
    _schema(desk)
    ident, avant, version = uuid.uuid4().hex, {}, ""
    desk.db.execute("BEGIN IMMEDIATE")
    try:  # tout est relu une fois le verrou pris : deux décisions au même instant ne s'écrasent pas
        x = _calcul(desk, owner, calcul)
        seq = D.en_vigueur(desk, x["cle"])[2]
        nouvelle = _nouvelle(desk, x)
        lien = lien_de(desk, calcul)
        ev = _evenement(desk, lien["evenement"]) if lien else None
        if nouvelle != attendu or nouvelle == x["date"] or not desk.db.in_transaction:
            raise Stop("selection")
        if choix == "deplacer":
            if not lien or not nouvelle or obstacle(desk, ev, nouvelle, lien, aujourdhui):
                raise Stop("selection")
            quand = _deplace(desk, ev, x["date"], nouvelle)
            row = agenda5634.update(desk, {"id": ev["id"], "base": ev["updated"]}, owner, when=quand, commit=False)
            desk.db.execute("UPDATE agenda5697 SET updated=? WHERE event_id=?", (row["updated"], ev["id"]))
            avant, version = {k: ev[k] for k in ("starts", "ends", "all_day")}, row["updated"]
            desk.db.execute("UPDATE liens133 SET debut=?, jour=? WHERE calcul=?", (row["starts"], _local(desk, row["starts"]).date().isoformat(), calcul))
            desk.db.execute("UPDATE calculs132 SET date=?, seq=? WHERE id=?", (nouvelle, seq, calcul))
        desk.db.execute("INSERT INTO decisions133(id,matter,calcul,cle,choix,evenement,ancienne,nouvelle,avant,version,seq,par) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (ident, x["matter"], calcul, x["cle"], choix, lien["evenement"] if lien else "", x["date"], nouvelle, json.dumps(dict(avant, seq=x["seq"])),
                         version, seq, str(owner)[:120]))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    desk.audit("delai133_" + choix, {"id": ident, "calcul": calcul, "matter": x["matter"]})
    return ident


def annuler(desk, owner, ident):
    """Remet l'événement et la date gardée, si l'événement n'a pas été retouché depuis."""
    from . import agenda5634

    if not _present(desk):
        raise Stop("refus")
    desk.db.execute("BEGIN IMMEDIATE")
    try:  # relu sous verrou : un même reçu ne s'annule pas deux fois
        row = desk.db.execute("SELECT calcul,choix,evenement,ancienne,avant,version FROM decisions133 WHERE id=? AND annule=''", (str(ident or ""),)).fetchone()
        if not row:
            raise Stop("refus")
        calcul, choix, evenement, ancienne, avant, version = row
        x = _calcul(desk, owner, calcul)
        avant = json.loads(avant)
        if not desk.db.in_transaction:
            raise Stop("selection")
        if choix == "deplacer":
            ev = _evenement(desk, evenement)
            if not ev or ev["updated"] != version or ev["status"] != "actif":
                raise Stop("evenement_modifie_entre_temps")
            row = agenda5634.update(desk, {"id": evenement, "base": version}, owner, commit=False,
                                    when=(datetime.fromisoformat(avant["starts"]), datetime.fromisoformat(avant["ends"]), avant["all_day"]))
            desk.db.execute("UPDATE agenda5697 SET updated=? WHERE event_id=?", (row["updated"], evenement))
            desk.db.execute("UPDATE liens133 SET debut=?, jour=? WHERE calcul=?", (avant["starts"], _local(desk, avant["starts"]).date().isoformat(), calcul))
            desk.db.execute("UPDATE calculs132 SET date=?, seq=? WHERE id=?", (ancienne, avant["seq"], calcul))
        desk.db.execute("UPDATE decisions133 SET annule=CURRENT_TIMESTAMP WHERE id=?", (ident,))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise
    desk.audit("delai133_annule", {"id": ident, "calcul": calcul, "matter": x["matter"]})


def _nouvelle(desk, x):
    from . import delais132 as D

    m, r, seq, _ = D.en_vigueur(desk, x["cle"])
    try:
        return D.calcul(desk, m, r, x["depart"], x["region"], json.loads(x["options"]), seq)["date"]
    except (Stop, ValueError):
        return ""


def derniere(desk, calcul, nouvelle):
    """Dernier choix en vigueur pour cette nouvelle date (« garder » ou « revoir »), ou ''."""
    if not _present(desk):
        return ""
    row = desk.db.execute("SELECT choix FROM decisions133 WHERE calcul=? AND nouvelle=? AND annule='' AND choix<>'deplacer' ORDER BY cree DESC,rowid DESC LIMIT 1", (calcul, nouvelle)).fetchone()
    return row[0] if row else ""


def recus(desk, owner, cle, limite=20):
    from . import pieces131

    if not _present(desk):
        return []
    noms = pieces131.autorises(desk, owner)
    champs = ("id", "matter", "choix", "ancienne", "nouvelle", "par", "cree", "evenement", "version")
    rows = desk.db.execute("SELECT %s FROM decisions133 WHERE cle=? AND annule='' ORDER BY cree DESC,rowid DESC" % ",".join(champs), (cle,))
    out = []
    for r in rows:
        d = dict(zip(champs, r))
        if d["matter"] in noms:
            out.append(dict(d, dossier=noms[d["matter"]]))
            if len(out) == limite:
                break
    return out


# ------------------------------------------------------------------------------------------------ écran
def choix_html(desk, prefix, csrf, x):
    """Quatre choix pour un calcul touché ; ``x`` vient d'``impact132.touches``."""
    from .atelier129 import bouton, e, hidden

    lien = lien_de(desk, x["id"])
    commun = hidden("fiche", x["cle"]) + hidden("calcul", x["id"]) + hidden("attendu", x["nouvelle"])
    out = principal = ""
    if lien:
        ev = _evenement(desk, lien["evenement"])
        motif = "calcul" if not x["nouvelle"] else obstacle(desk, ev, x["nouvelle"], lien)
        if ev:
            out += "<p><strong>%s</strong> · %s</p>" % (e(ev["title"]), _local(desk, ev["starts"]).strftime("%d/%m/%Y"))
        if motif:
            out += '<p role="note"><span>À revoir :</span> <span>%s</span></p>' % e(MOTIFS[motif])
        else:
            principal = bouton(prefix, csrf, "deplacer133", "Mettre à jour cet événement", commun)
    vu = derniere(desk, x["id"], x["nouvelle"])
    if vu == "revoir":
        out += "<p>Noté : à revoir.</p>"
    autres = bouton(prefix, csrf, "garderdate133", "Garder la date", commun)
    if vu != "revoir":
        autres += bouton(prefix, csrf, "revoir133", "À revoir", commun)
    out += '<div class="agd133-choix">' + principal + autres.replace('<button type="submit">', '<button type="submit" class="secondary">')
    return out + "</div>" + relier_html(desk, prefix, csrf, x, bool(lien))


def relier_html(desk, prefix, csrf, x, deja=False):
    from .atelier129 import bouton, e, hidden
    from .parcours132 import select

    evs = proposes(desk, x)
    titre = "Relier à un autre événement" if deja else "Relier à mon agenda"
    if not evs:
        return "" if deja else "<details><summary>%s</summary><p>Aucun événement isolé à venir dans ce dossier. Créez d’abord l’échéance dans l’agenda.</p></details>" % e(titre)
    choix = {r["id"]: _local(desk, r["starts"]).strftime("%d/%m/%Y") + " · " + r["title"] for r in evs}
    return "<details><summary>%s</summary>%s</details>" % (
        e(titre), bouton(prefix, csrf, "relier133", "Relier", hidden("fiche", x["cle"]) + hidden("calcul", x["id"]) + select("evenement", "Événement du dossier", choix)))


def recus_html(desk, owner, prefix, csrf, cle):
    from .atelier129 import bouton, e, hidden
    from .impact132 import _jour

    lignes = recus(desk, owner, cle)
    if not lignes:
        return ""
    noms = {"deplacer": "Événement mis à jour", "garder": "Date gardée", "revoir": "À revoir"}
    out = "".join(
        "<li><span>%s</span> · %s · %s → %s · %s · %s%s</li>"
        % (noms[d["choix"]], e(d["dossier"]), _jour(d["ancienne"]), e(_jour(d["nouvelle"])), e(d["cree"][:16]), e(d["par"]),
           bouton(prefix, csrf, "annuler133", "Annuler la mise à jour" if d["choix"] == "deplacer" else "Annuler ce choix", hidden("fiche", cle) + hidden("decision", d["id"])))
        for d in lignes)
    return "<details><summary>Décisions prises sur ces calculs</summary><ul>" + out + "</ul></details>"


ACTIONS = {"relier133": "Calcul relié à l’événement. L’agenda n’a pas changé.", "deplacer133": "Événement mis à jour. Les tâches du dossier n’ont pas bougé.",
           "garderdate133": "Date gardée. L’agenda n’a pas changé.", "revoir133": "Noté : à revoir. L’agenda n’a pas changé.", "annuler133": "Décision annulée."}


def agir(desk, owner, action, data):
    if action == "relier133":
        relier(desk, owner, data.get("calcul", ""), data.get("evenement", ""))
    elif action == "annuler133":
        annuler(desk, owner, data.get("decision", ""))
    else:
        decider(desk, owner, data.get("calcul", ""), {"deplacer133": "deplacer", "garderdate133": "garder", "revoir133": "revoir"}[action], data.get("attendu", ""))
    return '<p role="status">' + ACTIONS[action] + "</p>"

"""5.6.132 : calculs de délai gardés dans un dossier, et dossiers touchés quand une règle change.

- Garder un calcul est un geste de l'avocat : rien n'est inscrit à l'agenda, aucune échéance du dossier n'est modifiée.
- Le calcul gardé retient la règle, le départ, le territoire et la date obtenue ce jour-là. Il n'est jamais recalculé en silence.
- Quand une règle est corrigée (ou avant, en simulation), chaque calcul gardé est refait avec la nouvelle règle ; ceux dont la date change
  sont listés, ancienne et nouvelle dates côte à côte. La décision reste à l'avocat.
- Droits : seuls les dossiers visibles par la personne sont listés ; les autres sont comptés, sans nom."""
import json
import uuid

from .common import Stop

TABLE = """CREATE TABLE IF NOT EXISTS calculs132(id TEXT PRIMARY KEY, matter TEXT NOT NULL, cle TEXT NOT NULL, depart TEXT NOT NULL,
  region TEXT NOT NULL DEFAULT '', options TEXT NOT NULL DEFAULT '{}', date TEXT NOT NULL, seq INTEGER NOT NULL DEFAULT 0,
  base TEXT NOT NULL DEFAULT '', par TEXT NOT NULL, cree TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, retire TEXT NOT NULL DEFAULT '')"""
CHAMPS = ("id", "matter", "cle", "depart", "region", "options", "date", "seq", "base", "par", "cree")


def _present(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='calculs132'").fetchone())


def garder(desk, owner, mid, cle, depart, region, options, attendu):
    """Recalcule puis garde ; ``attendu`` est la date que l'avocat a sous les yeux : si la règle a changé entre-temps, rien n'est gardé."""
    from . import delais132 as D, pieces131

    if mid not in pieces131.autorises(desk, owner):
        raise Stop("refus")
    options = {k: options[k] for k in ("suspension", "fermes", "ouverts") if k in options}
    _, _, seq, base = D.en_vigueur(desk, cle)
    res = D.calculer(desk, cle, depart, region, options)
    if res["date"] != attendu:
        raise Stop("selection")
    ident = uuid.uuid4().hex
    with desk.db:
        desk.db.execute(TABLE)
        desk.db.execute(
            "INSERT INTO calculs132(id,matter,cle,depart,region,options,date,seq,base,par) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (ident, mid, cle, depart, str(region or "")[:80], json.dumps(options, ensure_ascii=False), res["date"], seq, base, str(owner)[:120]),
        )
    desk.audit("delai132_garde", {"id": ident, "matter": mid})
    return ident


def retirer(desk, owner, ident):
    """Le calcul n'est plus suivi ; la ligne reste dans l'historique du cabinet."""
    from . import agenda133, pieces131

    row = desk.db.execute("SELECT matter FROM calculs132 WHERE id=? AND retire=''", (ident,)).fetchone() if _present(desk.db) else None
    if not row or row[0] not in pieces131.autorises(desk, owner):
        raise Stop("refus")
    with desk.db:
        desk.db.execute("UPDATE calculs132 SET retire=CURRENT_TIMESTAMP WHERE id=?", (ident,))
        if agenda133._present(desk):   # l'événement redevient libre ; il n'est ni déplacé ni supprimé
            desk.db.execute("DELETE FROM liens133 WHERE calcul=?", (ident,))
    desk.audit("delai132_retire", {"id": ident, "matter": row[0]})


def suivis(desk, cle):
    """Tous les calculs suivis de cette règle, lus par pages : aucun plafond (5.6.133)."""
    out, apres = [], ("", "")
    while _present(desk.db):
        rows = desk.db.execute("SELECT %s FROM calculs132 WHERE cle=? AND retire='' AND (date,id)>(?,?) ORDER BY date,id LIMIT 500" % ",".join(CHAMPS), (cle, *apres)).fetchall()
        out += [dict(zip(CHAMPS, r)) for r in rows]
        if len(rows) < 500:
            break
        apres = (out[-1]["date"], out[-1]["id"])
    return out


def touches(desk, owner, cle, m, r, seq=0):
    """(calculs visibles dont la date change ou ne se calcule plus, nombre de calculs touchés dans des dossiers non visibles)."""
    from . import delais132 as D, pieces131

    noms = pieces131.autorises(desk, owner)
    vus, ailleurs = [], 0
    for x in suivis(desk, cle):
        try:
            nouvelle = D.calcul(desk, m, r, x["depart"], x["region"], json.loads(x["options"]), seq)["date"]
        except (Stop, ValueError):
            nouvelle = ""
        if nouvelle == x["date"]:
            continue
        if x["matter"] in noms:
            vus.append({**x, "dossier": noms[x["matter"]], "nouvelle": nouvelle})
        else:
            ailleurs += 1
    return vus, ailleurs


def _jour(iso):
    return "%s/%s/%s" % (iso[8:10], iso[5:7], iso[:4]) if iso else "à calculer à la main"


PAGE = 100   # lignes affichées ; le reste est annoncé et vient à mesure des décisions


def touches_html(desk, owner, prefix, cle, m, r, seq=0, simulation=False, csrf="", discret=False):
    """``csrf`` : la règle est enregistrée, chaque ligne porte ses choix (5.6.133, lot AGD)."""
    from . import agenda133
    from .atelier129 import e

    vus, ailleurs = touches(desk, owner, cle, m, r, seq)
    if not simulation:   # une date gardée exprès ne revient pas ; ce qui est « à revoir » reste, en fin de liste
        etats = {x["id"]: agenda133.derniere(desk, x["id"], x["nouvelle"]) for x in vus}
        vus = sorted((x for x in vus if etats[x["id"]] != "garder"), key=lambda x: etats[x["id"]] == "revoir")
    if discret and not vus:
        return ""
    total, vus = len(vus), vus[:PAGE]
    titre = "Dossiers que ce changement toucherait" if simulation else "Dossiers touchés par ce changement"
    if not vus and not ailleurs:
        return "<h4>" + titre + "</h4><p>Aucun calcul gardé ne change de date.</p>"
    out = "<h4>" + titre + "</h4>"
    if vus and csrf:   # une fiche par calcul : les choix restent visibles sur un petit écran
        out += "".join(
            '<article class="agd133"><p><a href="%s/dossier?id=%s">%s</a></p><p><span>Départ</span> %s · <span>Date gardée</span> %s → <span>Avec la nouvelle règle</span> <strong>%s</strong></p>%s</article>'
            % (e(prefix), e(x["matter"]), e(x["dossier"]), _jour(x["depart"]), _jour(x["date"]), e(_jour(x["nouvelle"])), agenda133.choix_html(desk, prefix, csrf, x))
            for x in vus)
        out += "<p>L’agenda ne change que si vous le demandez, ligne par ligne. Les tâches du dossier ne bougent pas.</p>"
    elif vus:
        out += (
            "<table><thead><tr><th>Dossier</th><th>Départ</th><th>Date gardée</th><th>Avec la nouvelle règle</th></tr></thead><tbody>"
            + "".join(
                '<tr><td><a href="%s/dossier?id=%s">%s</a></td><td>%s</td><td>%s</td><td><strong>%s</strong></td></tr>'
                % (e(prefix), e(x["matter"]), e(x["dossier"]), _jour(x["depart"]), _jour(x["date"]), e(_jour(x["nouvelle"])))
                for x in vus)
            + "</tbody></table><p>L’agenda ne change que si vous le demandez, ligne par ligne. Les tâches du dossier ne bougent pas.</p>"
        )
    if total > len(vus):
        out += "<p><strong>%d</strong> <span>autre(s) calcul(s) touché(s) : ils s’affichent à mesure de vos décisions.</span></p>" % (total - len(vus))
    if ailleurs:
        out += "<p><strong>%d</strong> <span>calcul(s) touché(s) dans des dossiers qui ne vous sont pas ouverts.</span></p>" % ailleurs
    return out


def suivis_html(desk, owner, prefix, csrf, cle):
    from . import agenda133, pieces131
    from .atelier129 import bouton, e, hidden

    noms = pieces131.autorises(desk, owner)
    tous = [x for x in suivis(desk, cle) if x["matter"] in noms]
    lignes = tous[:PAGE]
    if not lignes:
        return ""

    def relie(x):
        lien = agenda133.lien_de(desk, x["id"])
        return " · <span>Relié à l’agenda</span> " + _jour(lien["jour"]) if lien else agenda133.relier_html(desk, prefix, csrf, x)

    return (
        '<details><summary><span>Calculs gardés avec cette règle</span> (<span>%d</span>)</summary><ul>' % len(tous)
        + "".join(
            '<li><a href="%s/dossier?id=%s">%s</a> · %s → <strong>%s</strong>%s%s</li>'
            % (e(prefix), e(x["matter"]), e(noms[x["matter"]]), _jour(x["depart"]), _jour(x["date"]), relie(x),
               bouton(prefix, csrf, "retirer132", "Ne plus suivre", hidden("fiche", cle) + hidden("calcul", x["id"])))
            for x in lignes
        )
        + "</ul>"
        + ("<p>Seuls les 100 premiers calculs sont affichés ; tous restent suivis.</p>" if len(tous) > PAGE else "")
        + "</details>"
    )

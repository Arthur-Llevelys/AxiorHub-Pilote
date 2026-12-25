"""Dossier de procès local. L’index est consulté pour une seule affaire autorisée."""

from pathlib import Path
import json
from . import pieces131 as P
from .atelier129 import e, bouton, ROUTE
from .common import Stop

ROOT = Path(__file__).parent


def inventaire(desk, owner, mid):
    if mid not in P.autorises(desk, owner):
        raise Stop("refus")
    idx = P.DocumentIndex(desk.c["state_dir"], rag={"enabled": False})
    try:
        exclus = P.recherche.pieces_ecartees(desk, mid)
        rows = idx.db.execute(
            """SELECT DISTINCT source_id,path,etag,modified
                FROM knowledge_chunks WHERE matter=? AND kind='document'
                ORDER BY path LIMIT 501""",
            (mid,),
        ).fetchall()
        reste = 800000
        out = []
        incomplet = len(rows) > 500
        vus = set()
        ids = {}
        for sid, path, etag, modifie in rows[:500]:
            if path in exclus or path in vus or idx.source_confidential(mid, sid):
                continue
            doc = P.ancre.document_indexe(idx, mid, path)
            if not (etag or modifie) or not doc or doc[2] or doc[1] != (etag or modifie):
                incomplet = True
                continue
            t = doc[0] or ""
            extrait = t[: min(50000, reste)]
            reste -= len(extrait)
            incomplet |= len(t) != len(extrait) or not t
            out.append(dict(nom=path, version=doc[1], texte=extrait))
            vus.add(path)
            ids[path] = sid
        if mid not in P.autorises(desk, owner) or P.recherche.pieces_ecartees(desk, mid) != exclus:
            raise Stop("refus")
        for r in out:
            if idx.source_confidential(mid, ids[r["nom"]]):
                raise Stop("refus")
            doc = P.ancre.document_indexe(idx, mid, r["nom"])
            if not doc or doc[2] or doc[1] != r["version"] or not doc[0].startswith(r["texte"]):
                raise Stop("version")
        return {"docs": out, "partiel": incomplet}
    finally:
        idx.db.close()


def ouvert(desk, owner):
    """5.6.133 (lot PEN) : cet atelier suit la procédure pénale américaine. Il s'ouvre quand le cabinet pratique ce droit, à titre principal
    ou secondaire, ou quand un dossier accessible à la personne en relève."""
    from . import juridiction56120 as J

    return "US" in J.droits_pratiques(desk) or any("US" in J.droits(desk, mid) for mid in P.autorises(desk, owner))


def ferme(prefix):
    return (
        '<div class="ac129"><h1>Préparer le procès</h1><p>Cet atelier suit la procédure pénale des États-Unis. Il s’ouvre quand le droit des États-Unis '
        'figure parmi les droits pratiqués par le cabinet, ou dans un dossier.</p><p>Vos fichiers déjà enregistrés sur votre poste ne changent pas.</p><p><a class="button" href="'
        + e(prefix + "/parametres?rubrique=droit")
        + '">Choisir les droits du cabinet</a> <a href="'
        + e(prefix + ROUTE + "?vue=penal")
        + '">Ouvrir Pénal sensible</a></p></div>'
    )


def route(desk, owner, prefix, csrf, args, data):
    from .parcours132 import select

    vue = args.get("vue", "")
    headers = [("Cache-Control", "private, no-store"), ("Referrer-Policy", "same-origin")]
    if not data and vue in ("proces132js", "proces132css"):
        ext = "css" if vue.endswith("css") else "js"
        return dict(
            status="200 OK",
            kind=("text/css" if ext == "css" else "application/javascript") + "; charset=utf-8",
            body=(ROOT / "static" / ("proces132." + ext)).read_text(encoding="utf-8"),
            headers=headers,
        )
    choix = P.autorises(desk, owner)
    mid = data.get("affaire", "")
    doc = inventaire(desk, owner, mid) if data else None
    retour = '<a href="' + e(prefix + ROUTE + "?vue=cabinet132") + '">Retour au cabinet</a>'
    retour += (
        '<a target="_blank" rel="noopener noreferrer" href="'
        + e(prefix + ROUTE + "?vue=penal")
        + '">Ouvrir Pénal sensible</a>'
    )
    form = (
        bouton(prefix, csrf, "proces132", "Charger l’index", select("affaire", "Dossier autorisé", choix, mid))
        if choix
        else "<p>Aucun dossier accessible.</p>"
    )
    html = (ROOT / "data/proces132.html").read_text(encoding="utf-8")
    page = (
        html.replace("<!--OUTILS-->", retour + form)
        .replace("proces132.css", e(prefix + ROUTE + "?vue=proces132css"))
        .replace("proces132.js", e(prefix + ROUTE + "?vue=proces132js"))
    )
    page = page.replace("<!--INDEX-->", e(json.dumps(doc, ensure_ascii=False)) if doc else "")
    return dict(status="200 OK", kind="text/html; charset=utf-8", body=page, headers=headers)

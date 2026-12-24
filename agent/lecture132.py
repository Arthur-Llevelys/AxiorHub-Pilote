"""Rapprochement de pièces. Les extraits et les notes de contrôle restent dans le dossier."""

from collections import Counter
import re
from . import references132 as refs
from .common import Stop

TITRE = re.compile(
    r"(?im)^[ \t]*(?:\[page \d+\]|article\s+\d+|clause\s+\d+|(?:par ces motifs|dispositif|discussion|en fait|en droit|annexe|pièce|audition|faits|motifs|anlage|anexo|hechos|anträge|reasons|exhibit|artículo|pykälä)\b|\d+(?:\.\d+){1,4}\s+\w)"
)


def frontiere(texte, debut, fin):
    """Privilégier la dernière rupture structurelle dans la seconde moitié d'un bloc."""
    dernier = None
    for m in TITRE.finditer(texte, debut, fin):
        dernier = m.start()
    return dernier


def identifiant(question):
    if not refs.FACTURE.search(refs.normaliser(question)):
        return None
    ids = refs.references(question)
    return ids if len(ids) == 1 else None


def exact(ids, texte):
    lues = refs.references(texte or "") or refs.references(refs.chiffres(texte))   # scan : zéro ou un pris pour une lettre
    return not ids or lues == ids


def filtrer(question, passages):
    """Pas de restriction pour la synthèse générale ou une comparaison multi-factures."""
    ids = identifiant(question)
    if not ids:
        return passages, {}
    gardes = [p for p in passages if exact(ids, p.get("extrait"))]
    return gardes, dict(
        reference_exigee=True, ecartes_reference=len(passages) - len(gardes), sans_reference_exacte=not gardes
    )


def bilan(desk, owner, mid):
    from . import etatdoc56117 as E, pieces131 as P
    from .recherche5695 import pieces_ecartees

    if mid not in P.autorises(desk, owner):
        raise Stop("refus")
    etats = E.etats_dossier(desk, mid, chemins=(), avec_signalements=False)
    exclus = pieces_ecartees(desk, mid)
    # Compteurs du registre, y compris les états partiels connus. Aucun chemin détaillé.
    c = Counter(x["etat"] for p, x in etats.items() if p not in exclus)
    if mid not in P.autorises(desk, owner):
        raise Stop("refus")
    from .decoupe132 import avancement
    from .index import DocumentIndex

    i = DocumentIndex(desk.c["state_dir"], rag={"enabled": False})
    try:
        faits, a_faire = avancement(i.db, mid)
    finally:
        i.db.close()
    return {
        "decoupage": (faits, a_faire),
        "etats": dict(c),
        "total": sum(c.values()),
        "exclus": len(set(etats) & exclus),
        "en_cours": E.analyse_en_cours(desk, mid),
    }


def couverture(desk, owner, mid):
    from .etatdoc56117 import ETATS
    from .atelier129 import e

    r = bilan(desk, owner, mid)
    lignes = " · ".join("<span>" + e(ETATS.get(k, "Non classé")) + "</span> " + str(v) for k, v in sorted(r["etats"].items()))
    if r["exclus"]:
        lignes += " · <span>Pièces retirées</span> " + str(r["exclus"])
    faits, tous = r["decoupage"]
    if faits < tous:
        lignes += " · <span>Index en cours de mise à jour</span> " + str(faits) + " / " + str(tous)
    avertir = r["en_cours"] or not r["total"] or r["total"] != r["etats"].get("indexe", 0)
    return (
        "<aside><h3>État de l’index</h3><p>"
        + (lignes or "Aucun texte dans l’index")
        + "</p>"
        + (
            '<p role="alert">Lecture incomplète ou en cours. Vérifiez les originaux avant de conclure.</p>'
            if avertir
            else ""
        )
        + "<small>Compteurs du registre, sans vérification de chaque page. Les pièces écartées ou confidentielles ne servent pas à cette recherche.</small></aside>"
    )


def controle(desk, owner, mid, question, citations):
    """Relire les versions, les droits et les pièces exclues juste avant la présentation."""
    from . import pieces131 as P, recherche5695 as R, citations56117 as C
    from .index import DocumentIndex

    if mid not in P.autorises(desk, owner):
        raise Stop("refus")
    if not citations:
        return []
    i = DocumentIndex(desk.c["state_dir"], rag={"enabled": False})
    try:
        exclus = R.pieces_ecartees(desk, mid)
        valides = []
        for c in citations:
            path = c["document"]
            row = i.db.execute(
                "SELECT source_id,etag,modified FROM knowledge_chunks WHERE matter=? AND path=? AND kind='document' ORDER BY chunk_no LIMIT 1",
                (mid, path),
            ).fetchone()
            if not row or (row[1] or row[2]) != c["version"] or i.source_confidential(mid, row[0]):
                continue
            doc = C.document_indexe(i, mid, path)
            if not doc or doc[2] or doc[1] != c["version"]:
                continue
            r = C.relire_une(i, mid, c, exclus)
            if (
                r["etat"] == "retrouvee"
                and r["extrait"] == c["extrait"]
                and r["debut"] == c["debut"]
                and exact(identifiant(question), r["extrait"])
            ):
                valides.append(r)
        if mid not in P.autorises(desk, owner):
            raise Stop("refus")
        return valides
    finally:
        i.db.close()

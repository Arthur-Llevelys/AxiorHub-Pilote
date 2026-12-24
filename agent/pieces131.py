"""Vérification extractive sur l'index d'un seul dossier, sans requête à une IA."""

import re
import sqlite3

from . import acces5697 as droits, citations56117 as ancre, citations56119 as pertinence
from . import dossiers130 as dossiers, recherche5695 as recherche
from .common import Stop
from .index import DocumentIndex

ROLE = "administrateur"
STYLE = ("regles", "trames")


def sources_style(data):
    return [*STYLE, "corrections"] if data.get("avec_corrections") == "oui" else list(STYLE)


def verifier_style(data):
    # Le profil n'accepte ni dossier, ni correspondance, ni ajout d'une autre famille de sources.
    if (
        data.get("source") not in (list(STYLE), [*STYLE, "corrections"])
        or data.get("dossier")
        or data.get("masquer") != "oui"
    ):
        raise Stop("selection")


def autorises(desk, owner):
    exclus = droits.masques(desk, (owner, ROLE))
    return {k: v for k, v in dossiers.disponibles(desk).items() if k not in exclus}


def extraits(bloc, question, seuil):
    # Une borne de page ne sert jamais de preuve. Ne pas couper un nombre en fin de fenêtre.
    for portion in re.split(r"\[Page \d+\]", bloc):
        for phrase in re.split(r"(?<=[.!?])\s+|\n+", portion):
            phrase = phrase.strip()
            if len(phrase) > 850:
                phrase = recherche._extrait(phrase, recherche._mots(question), 800).strip("… ")
            references = set(re.findall(r"\d+", question))
            if not references.issubset(set(re.findall(r"\d+", phrase))):
                continue
            if len(phrase) > 850:
                continue
            if len(phrase) >= ancre.MINIMUM and pertinence.proximite(question, phrase) >= seuil:
                yield phrase


def relire(desk, owner, mid, index, choix):
    if mid not in autorises(desk, owner):
        raise Stop("refus")
    exclus = recherche.pieces_ecartees(desk, mid)
    out = []
    for c, source_id in choix:
        if index.source_confidential(mid, source_id):
            continue
        actuel = ancre.document_indexe(index, mid, c["document"])
        if not actuel or actuel[2] or actuel[1] != c["version"]:
            continue
        r = ancre.relire_une(index, mid, c, exclus)
        if r["etat"] == "retrouvee" and r["extrait"] == c["extrait"] and r["debut"] == c["debut"]:
            out.append(r)
    if mid not in autorises(desk, owner):
        raise Stop("refus")
    return out


def chercher(desk, owner, mid, question):
    if not mid or mid not in autorises(desk, owner):
        raise Stop("refus")
    question = question.strip()
    if not 2 <= len(question) <= 350 or not recherche._mots(question):
        return []
    idx = DocumentIndex(desk.c["state_dir"], rag={"enabled": False})
    try:
        # ranked_chunks seul peut renvoyer les documents récents, même sans correspondance.
        matches = idx.lexical_keys(mid, [question])
        if not matches:
            return []
        rows, _ = idx.ranked_chunks(mid, [question], limit=24, kinds={"document"})
        exclus = recherche.pieces_ecartees(desk, mid)
        seuil = max(0.35, pertinence.seuil(desk))
        candidats = []
        vus = set()
        for row, score in rows:
            affaire, sid, path, etag, modifie, kind, num, texte = row[:8]
            if affaire != mid or kind != "document" or (sid, num) not in matches or path in exclus:
                continue
            version = etag or modifie
            if not version or idx.source_confidential(mid, sid):
                continue
            doc = ancre.document_indexe(idx, mid, path)
            if not doc or doc[2] or doc[1] != version:
                continue
            from .lecture132 import identifiant, exact
            cible = identifiant(question)
            for phrase in extraits(texte, question, seuil):
                if not exact(cible, phrase):
                    continue
                if (path, phrase) in vus:
                    continue
                vus.add((path, phrase))
                c = ancre.ancrer(idx, mid, path, phrase, version)
                if c and c["extrait"] in doc[0] and doc[0].count(c["extrait"]) == 1:
                    candidats.append((pertinence.proximite(question, phrase), score, c, sid))
                if len(candidats) >= 64:
                    break
            if len(candidats) >= 64:
                break
        candidats.sort(key=lambda x: (-x[0], -x[1], x[2]["document"], x[2]["debut"]))
        choix = []
        compte = {}
        for _, _, c, sid in candidats:
            if compte.get(sid, 0) < 2:
                choix.append((c, sid))
                compte[sid] = compte.get(sid, 0) + 1
            if len(choix) >= 6:
                break
        return relire(desk, owner, mid, idx, choix)
    finally:
        idx.db.close()


def divergences(citations):
    """Plusieurs dates ou plusieurs montants. « 1er mars 2024 » et « 01/03/2024 » sont la même date, « 9 157 € » et « 9.157,00 euros » la même somme."""
    from .ancrage131 import valeurs

    cles = set()
    for c in citations:
        cles.update(valeurs(c["extrait"]))
    montants = {x for x in cles if x.endswith("euros")}
    return len(montants) > 1 or len(cles - montants) > 1


def page(desk, owner, prefix, csrf, data):
    from .atelier129 import bouton, e, ROUTE

    debut = '<div class="ac129"><header><h1>Vérifier dans les pièces</h1><p>Un seul dossier · Recherche locale sans envoi à un modèle</p></header>'
    fin = '<p><a href="' + e(prefix + ROUTE) + '">Retour à l’atelier</a></p></div>'
    try:
        choix = autorises(desk, owner)
        mid = data.get("affaire", "")
        question = data.get("question", "")
        resultats = ""
        if data.get("faire") == "pieces131":
            from . import lecture132
            citations = chercher(desk, owner, mid, question)
            lecture = lecture132.couverture(desk, owner, mid)
            citations = lecture132.controle(desk, owner, mid, question, citations)
            choix = autorises(desk, owner)
            if mid not in choix:
                raise Stop("refus")
            resultats = "<section><h2>" + e(choix[mid]) + "</h2>" + lecture
            if lecture132.identifiant(question):
                resultats += "<p>Référence de facture complète recherchée. Vérifiez le montant et les paiements sur la pièce originale.</p>"
            if not citations:
                resultats += (
                    "<p>Aucun extrait assez précis et vérifiable. Contrôlez l’indexation ou reformulez la question.</p>"
                )
            if divergences(citations):
                resultats += '<p role="alert">Plusieurs dates ou montants distincts. Vérifiez leur objet et les versions avant de conclure.</p>'
            for c in citations:
                resultats += "<article>" + ancre.lien(prefix, mid, c) + "<pre>" + e(c["extrait"]) + "</pre></article>"
            resultats += "</section>"
        options = '<option value="">Choisir un dossier</option>' + "".join(
            '<option value="%s"%s>%s</option>' % (e(k), " selected" if k == mid else "", e(v))
            for k, v in sorted(choix.items(), key=lambda x: x[1])
        )
        corps = (
            '<label>Dossier<select required name="affaire">' + options + "</select></label>"
            '<label>Question ou termes à retrouver<input name="question" required maxlength="350" autocomplete="off" value="'
            + e(question[:350])
            + '"></label>'
        )
        info = "<p>Jusqu’à six passages de la version indexée. Les originaux peuvent avoir changé. Les extraits ne constituent pas une conclusion juridique.</p>"
        return "200 OK", debut + bouton(
            prefix, csrf, "pieces131", "Rechercher les passages", corps
        ) + info + resultats + fin
    except (Stop, OSError, ValueError, sqlite3.Error):
        return (
            "422 Unprocessable Entity",
            debut + '<p role="alert">Recherche indisponible. Vérifiez le dossier et les autorisations.</p>' + fin,
        )

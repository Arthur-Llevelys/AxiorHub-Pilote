"""Vérification extractive sur l'index d'un seul dossier ; aucune IA extérieure, aucun texte rédigé : seulement des extraits relus dans la pièce."""

from email.utils import parsedate_to_datetime
import re
import sqlite3

from . import acces5697 as droits, citations56117 as ancre, citations56119 as pertinence
from . import dossiers130 as dossiers, recherche5695 as recherche
from .common import Stop, fold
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


VUS = 3          # passages montrés d'emblée ; les autres sous « Voir plus »


def perimetre(data):
    """RAG-01 : morceau du nom d'une pièce et période (dates de modification des pièces) ; rien d'indiqué : tout le dossier."""
    piece = " ".join(str(data.get("piece") or "").split())[:120]
    dates = []
    for cle in ("du", "au"):
        brut = str(data.get(cle) or "").strip()
        if brut and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", brut):
            raise Stop("date_invalide")
        dates.append(brut)
    return {"piece": piece, "du": dates[0], "au": dates[1]}


def chemins(index, mid, cadre):
    """Pièces du périmètre, ou None sans restriction. Une pièce sans date connue n'entre pas dans une période."""
    if not cadre or not any(cadre.values()):
        return None
    mots = fold(cadre["piece"]).split()
    out = set()
    for path, modifie in index.db.execute("SELECT path,modified FROM docs WHERE matter=?", (mid,)):
        nom, jour = fold(str(path).rsplit("/", 1)[-1]), _jour(modifie)
        if all(m in nom for m in mots) and (not cadre["du"] or (jour and jour >= cadre["du"])) and (not cadre["au"] or (jour and jour <= cadre["au"])):
            out.add(path)
    return out


def _jour(modifie):
    """« 2026-10-01T… » ou « Thu, 01 Oct 2026 … » → « 2026-10-01 » ; vide si la date est illisible."""
    brut = str(modifie or "")
    if re.match(r"\d{4}-\d{2}-\d{2}", brut):
        return brut[:10]
    try:
        return parsedate_to_datetime(brut).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def chercher(desk, owner, mid, question, cadre=None):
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
        permis = chemins(idx, mid, cadre)
        rows, _ = idx.ranked_chunks(mid, [question], limit=24, kinds={"document"}, pieces=permis)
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


PROCHES = 4   # passages proches par le sens, montrés à part et après les autres


def proches(desk, owner, mid, question, deja=(), cadre=None):
    """5.6.133 (lot RAG) : passages trouvés par le sens, quand la recherche par le sens est active. Le service commun les choisit (longues pièces
    relues par petites fenêtres) ; chacun est relu mot pour mot dans la version indexée. Ils n'emploient pas forcément les mots de la question :
    l'écran le dit. Une référence exacte ne se cherche jamais ainsi."""
    from .lecture132 import identifiant

    if mid not in autorises(desk, owner):
        raise Stop("refus")
    question = question.strip()
    if not 2 <= len(question) <= 350 or not recherche._mots(question) or identifiant(question):
        return []
    idx = DocumentIndex(desk.c["state_dir"], desk.c.get("rag"), desk.c.get("ollama"))
    try:
        if not idx._semantique():
            return []
        try:   # IA locale seulement, pour chercher avec d'autres mots ; absente, la question sert telle quelle
            from .fiches132 import modele_local
            modele = modele_local(desk, mid)
        except Stop:
            modele = None
        vus, _ = recherche.chercher(desk, mid, question, 12, owner, ROLE, index=idx, memoire=False, kinds={"document"}, modele=modele,
                                   pieces=chemins(idx, mid, cadre))
        choix, pris = [], [(c["document"], c["debut"], c["fin"]) for c in deja]
        for v in vus:
            if v["confidentiel"] or v["nature"] != "document":
                continue
            extrait = re.sub(r"^(?:\[Page \d+\]\s*)+", "", v["extrait"].strip("… ")).strip()
            c = ancre.ancrer(idx, mid, v["document"], extrait, v["version"] or v["date"])
            if not c or any(d == c["document"] and a < c["fin"] and c["debut"] < b for d, a, b in pris):
                continue
            pris.append((c["document"], c["debut"], c["fin"]))
            choix.append((c, v["source_id"]))
            if len(choix) >= PROCHES:
                break
        return relire(desk, owner, mid, idx, choix)
    finally:
        idx.db.close()


def divergences(citations, dates_seules=False):
    """Plusieurs dates ou plusieurs montants. « 1er mars 2024 » et « 01/03/2024 » sont la même date, « 9 157 € » et « 9.157,00 euros » la même somme."""
    from .ancrage131 import valeurs

    cles = set()
    for c in citations:
        cles.update(valeurs(c["extrait"]))
    montants = {x for x in cles if x.endswith("euros")}
    return (len(montants) > 1 and not dates_seules) or len(cles - montants) > 1


def montants(citations):
    """RAG-05 : [(montant tel qu'écrit, portée, citation)] quand les passages portent des montants différents ; [] sinon. Une devise, un HT et un TTC, un
    « par an » et un « par sinistre » ne sont jamais confondus : chaque montant garde sa monnaie et sa portée."""
    from .ecarts133 import MONNAIE, PORTEE, _montants, _simple

    out, cles = [], set()
    for c in citations:
        for phrase in re.split(r"(?<=[.!?;])\s+|\n+", c["extrait"]):
            s = _simple(phrase)
            for m in MONNAIE.finditer(s):
                cle = tuple(sorted(x for x in _montants(m.group(0)) if x[0] != "portee"))
                if not cle or cle[0][1] in ("%", "pour cent"):
                    continue
                portee = " ".join(dict.fromkeys(p.group(0) for p in PORTEE.finditer(s)))
                cles.add((cle, portee))
                if (cle, portee, c["document"]) not in [x[0] for x in out]:
                    out.append(((cle, portee, c["document"]), m.group(0), portee, c))
    return [x[1:] for x in out] if len(cles) > 1 else []


def _auteurs(desk, mid):
    """{chemin: auteur connu} ; vide si l'auteur n'a jamais été renseigné."""
    try:
        return {p: a for p, a in desk.db.execute("SELECT path,COALESCE(NULLIF(emetteur,''),piece_partie) FROM source_versions5689 WHERE matter=? AND etat='courante'", (mid,)) if a}
    except sqlite3.Error:
        return {}


def _montants_html(e, prefix, mid, lignes, auteurs):
    return ('<section role="alert"><h3>Montants différents</h3><p>Comparez leur objet, leur auteur et leur portée. Rien n’est additionné ni converti.</p><ul>'
            + "".join("<li><b>%s</b>%s · %s · <span>%s</span> %s</li>" % (
                e(re.sub(r"\d{4,}", lambda n: "{:,}".format(int(n.group(0))).replace(",", "\u00a0"), m, count=1)), " · " + e(portee) if portee and portee not in m else "", ancre.lien(prefix, mid, c),
                "Auteur :" if auteurs.get(c["document"]) else "Auteur non renseigné", e(auteurs.get(c["document"], ""))) for m, portee, c in lignes[:12]) + "</ul></section>")


def _dates(desk, mid):
    idx = DocumentIndex(desk.c["state_dir"], rag={"enabled": False})
    try:
        return dict(idx.db.execute("SELECT path,modified FROM docs WHERE matter=?", (mid,)))
    finally:
        idx.db.close()


def citer(c, jour=""):
    """RAG-04 : le passage tel qu'il a été lu, entre guillemets, avec sa pièce, sa page et sa version. Jamais un résumé."""
    ou = [c["document"].replace("\\", "/").rsplit("/", 1)[-1]]
    if c.get("page"):
        ou.append("p. %s" % c["page"])
    if jour:
        ou.append("version du %s/%s/%s" % (jour[8:], jour[5:7], jour[:4]))
    return "« %s » (%s)" % (" ".join(c["extrait"].split()).strip("«» "), ", ".join(ou))


def _copier(e, c, jour):
    return ('<div class="copier133"><button type="button" class="secondary" data-copier133>Copier avec la référence</button> <span role="status" hidden>Copié : collez-le dans votre projet.</span>'
            '<textarea hidden readonly rows="4" translate="no" data-no-dictation aria-label="Passage et référence">%s</textarea></div>' % e(citer(c, jour)))


def _fiche(e, prefix, mid, c, nature, dates):
    from . import lecture132
    jour = _jour(dates.get(c["document"]))
    detail = ["<span>%s</span>" % nature]
    if jour:
        detail.append("<span>Version du</span> %s/%s/%s" % (jour[8:], jour[5:7], jour[:4]))
    return "<article>" + ancre.lien(prefix, mid, c) + "<p><small>" + " · ".join(detail) + "</small></p><pre>" + e(c["extrait"]) + "</pre>" + _copier(e, c, jour) + '<p><a href="%s">Comparer avec l’original</a></p></article>' % e(lecture132.lien_lecture(prefix, mid, c["document"], c.get("page")))


def _rien(bilan, cadre, voisins):
    """RAG-06 : dire pourquoi un passage peut manquer, au lieu d'un simple « aucun résultat »."""
    etats, motifs = bilan["etats"], []
    if not bilan["total"]:
        motifs.append("Aucune pièce de ce dossier n’est encore lue : importez-la ou lancez l’analyse du dossier.")
    if etats.get("ocr_necessaire") or etats.get("erreur"):
        motifs.append("Des pièces n’ont pas pu être lues : la réponse peut s’y trouver.")
    if etats.get("lecture_partielle"):
        motifs.append("Des pièces ne sont lues qu’en partie : ouvrez les pages non lues.")
    if bilan["en_cours"] or etats.get("recu") or etats.get("en_lecture") or bilan["longues"][0] < bilan["longues"][1]:
        motifs.append("La lecture n’est pas terminée : recommencez plus tard.")
    if any(cadre.values()):
        motifs.append("La recherche est limitée à une partie des pièces : élargissez-la.")
    if not motifs:
        motifs.append("Toutes les pièces sont lues : essayez le mot employé dans la pièce.")
    titre = "Aucun extrait ne reprend les mots de la question." if voisins else "Je n’ai pas trouvé ce passage dans les pièces consultées."
    return "<p>" + titre + "</p><ul>" + "".join("<li>" + m + "</li>" for m in motifs) + "</ul>"


def page(desk, owner, prefix, csrf, data):
    from .atelier129 import bouton, e, ROUTE

    debut = '<div class="ac129"><header><h1>Vérifier dans les pièces</h1><p>Un seul dossier · Recherche sur votre installation, rien n’est envoyé à une IA extérieure</p></header>'
    fin = '<script defer src="' + e(prefix) + '/static/copier133.js"></script><p><a href="' + e(prefix + ROUTE + "?vue=versions133") + '">Voir les changements entre deux versions</a></p><p><a href="' + e(prefix + ROUTE) + '">Retour à l’atelier</a></p></div>'
    try:
        choix = autorises(desk, owner)
        mid = data.get("affaire", "")
        question = data.get("question", "")
        resultats = ""
        if data.get("faire") == "pieces131":
            from . import lecture132
            cadre = perimetre(data)
            citations = chercher(desk, owner, mid, question, cadre)
            voisins = proches(desk, owner, mid, question, citations, cadre)
            bilan = lecture132.bilan(desk, owner, mid)
            lecture = lecture132.couverture(desk, owner, mid, bilan, prefix)
            citations = lecture132.controle(desk, owner, mid, question, citations)
            voisins = lecture132.controle(desk, owner, mid, question, voisins)
            choix = autorises(desk, owner)
            if mid not in choix:
                raise Stop("refus")
            resultats = "<section><h2>" + e(choix[mid]) + "</h2>" + lecture
            if lecture132.identifiant(question):
                resultats += "<p>Référence de facture complète recherchée. Vérifiez le montant et les paiements sur la pièce originale.</p>"
            if not citations:
                resultats += _rien(bilan, cadre, voisins)
            contraires = montants(citations)
            if divergences(citations, dates_seules=bool(contraires)):   # les montants ont leur propre encadré
                resultats += '<p role="alert">Plusieurs dates ou montants distincts. Vérifiez leur objet et les versions avant de conclure.</p>'
            if contraires:
                resultats += _montants_html(e, prefix, mid, contraires, _auteurs(desk, mid))
            dates = _dates(desk, mid)
            fiches = [_fiche(e, prefix, mid, c, "Reprend vos mots", dates) for c in citations] + [_fiche(e, prefix, mid, c, "Proche par le sens", dates) for c in voisins]
            if voisins:
                resultats += "<p>« Proche par le sens » : le passage n’emploie pas forcément vos mots. Lisez-le avant de conclure : le dossier peut ne pas répondre.</p>"
            resultats += "".join(fiches[:VUS])
            if len(fiches) > VUS:
                resultats += "<details><summary>Voir plus</summary>" + "".join(fiches[VUS:]) + "</details>"
            resultats += "</section>"
        options = '<option value="">Choisir un dossier</option>' + "".join(
            '<option value="%s"%s>%s</option>' % (e(k), " selected" if k == mid else "", e(v))
            for k, v in sorted(choix.items(), key=lambda x: x[1])
        )
        corps = (
            '<label>Dossier<select required name="affaire">' + options + "</select></label>"
            '<label>Question ou termes à retrouver<input name="question" required maxlength="350" autocomplete="off" value="'
            + e(question[:350])
            + '"></label><details%s><summary>Limiter la recherche</summary><label>Nom de la pièce, en tout ou partie<input name="piece" maxlength="120" autocomplete="off" value="%s"></label>'
            '<label>Pièces datées du<input type="date" name="du" value="%s"></label><label>au<input type="date" name="au" value="%s"></label></details>'
            % (" open" if any(data.get(k) for k in ("piece", "du", "au")) else "", *(e(str(data.get(k) or "")[:120]) for k in ("piece", "du", "au")))
        )
        info = "<p>Passages de la version indexée. Les originaux peuvent avoir changé. Les extraits ne constituent pas une conclusion juridique.</p>"
        return "200 OK", debut + bouton(
            prefix, csrf, "pieces131", "Rechercher les passages", corps
        ) + info + resultats + fin
    except (Stop, OSError, ValueError, sqlite3.Error):
        return (
            "422 Unprocessable Entity",
            debut + '<p role="alert">Recherche indisponible. Vérifiez le dossier et les autorisations.</p>' + fin,
        )

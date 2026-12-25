"""Point d'entrée 5.6.132. Les réglages effectifs restent dans les formulaires du moteur."""

import re
import sqlite3
from urllib.parse import urlencode
from .common import Stop
from .atelier129 import e, bouton, date, hidden, ROUTE
from . import acces5697 as droits, qualite56121 as qualite, packs56121 as packs
from . import pieces131 as pieces
from .i18n5631 import current

ROLE = "administrateur"
ONGLETS = {
    "depart": "Configurer le cabinet",
    "mission": "Préparer une mission",
    "suivi": "À surveiller",
    "qualite": "Mes corrections",
    "pays": "Langues et droits",
}
POSTS = {
    "etape132": "depart",
    "chercher132": "depart",
    "verifier132": "depart",
    "lecture132": "depart",
    "mission132": "mission",
    "choix132": "qualite",
    "pays132": "pays",
    "delai132": "pays",
    "modifier132": "pays",
    "restaurer132": "pays",
    "garder132": "pays",
    "retirer132": "pays",
    "relier133": "pays",
    "deplacer133": "pays",
    "garderdate133": "pays",
    "revoir133": "pays",
    "annuler133": "pays",
}
ETAPES = (
    ("Mon cabinet", "cabinet", "Vérifiez les comptes, les rôles et les accès réservés.", ("demarrage", "deontologie")),
    ("Mes dossiers", "stockage", "Connectez les dossiers puis ouvrez une pièce de test.", ("connexions", "documents")),
    ("Ma messagerie", "messagerie", "Vérifiez la boîte et la signature sur un brouillon fictif.", ("connexions",)),
    (
        "Mon IA et mes données",
        "ia",
        "Vérifiez le fournisseur, les destinations autorisées et le mode de traitement.",
        ("donnees", "deontologie"),
    ),
    (
        "Mes automatismes",
        "routines",
        "Vérifiez les pauses, le fuseau horaire et les routines avant programmation.",
        ("horaires", "agenda"),
    ),
    (
        "Langues et droits",
        "droit",
        "Contrôlez le pays, la langue du document et la portée du pack.",
        ("interface", "recherche"),
    ),
)
LANGUES = {"fr": "Français", "en": "English", "de": "Deutsch", "es": "Español", "fi": "Suomi"}
LIBELLES = {
    "en": [
        "Set up the firm",
        "Prepare a task",
        "Watchlist",
        "My corrections",
        "Languages and laws",
        "My firm",
        "My cases",
        "My mail",
        "AI and data",
        "Automation",
        "Language and law",
    ],
    "de": [
        "Kanzlei einrichten",
        "Aufgabe vorbereiten",
        "Beobachten",
        "Meine Korrekturen",
        "Sprachen und Recht",
        "Meine Kanzlei",
        "Meine Akten",
        "Meine E-Mails",
        "KI und Daten",
        "Automatisierung",
        "Sprache und Recht",
    ],
    "es": [
        "Configurar el despacho",
        "Preparar una tarea",
        "Seguimiento",
        "Mis correcciones",
        "Idiomas y derecho",
        "Mi despacho",
        "Mis expedientes",
        "Mi correo",
        "IA y datos",
        "Automatizaciones",
        "Idioma y derecho",
    ],
    "fi": [
        "Toimiston asetukset",
        "Valmistele tehtävä",
        "Seuranta",
        "Korjaukseni",
        "Kielet ja oikeus",
        "Toimistoni",
        "Asiani",
        "Sähköposti",
        "Tekoäly ja tiedot",
        "Automaatiot",
        "Kieli ja oikeus",
    ],
}


def trad(i, defaut):
    return LIBELLES[current()][i] if current() in LIBELLES else defaut


def lien(prefix, chemin, titre, courant=False):
    ici = ' aria-current="page"' if courant else ""
    return '<a class="button ghost"' + ici + ' href="' + e(prefix + chemin) + '">' + e(titre) + "</a>"


def select(nom, titre, options, retenu=""):
    return (
        "<label>"
        + e(titre)
        + '<select required name="'
        + e(nom)
        + '"><option value="">—</option>'
        + "".join(
            '<option value="%s"%s>%s</option>' % (e(k), " selected" if k == retenu else "", e(v))
            for k, v in options.items()
        )
        + "</select></label>"
    )


def depart(desk, owner, prefix, csrf, data, env, auth):
    from . import parametres5621 as par, reglages56122

    cle = "parcours132:" + owner
    suivis = set(desk.settings(cle, []) or []) & {x[1] for x in ETAPES}
    if data.get("faire") == "etape132":
        if data.get("cle") not in {x[1] for x in ETAPES} or data.get("etat") not in ("oui", "non"):
            raise Stop("selection")
        (suivis.add if data["etat"] == "oui" else suivis.discard)(data["cle"])
        desk.setting(cle, sorted(suivis))
    from . import etapes132 as V, fiches132 as F

    message = ""
    if data.get("faire") == "verifier132":
        V.verifier(desk)
        message = '<p role="status">Vérification lancée. Rechargez cette page dans une minute.</p>'
    elif data.get("faire") == "lecture132":
        if data.get("etat") not in ("oui", "non"):
            raise Stop("selection")
        F.regler(desk, data["etat"] == "oui", owner)
    noms = {k: v for k, v, _ in par.RUBRIQUES}
    etapes, quand, ancien = V.etats(desk)
    prets = sum(1 for v in etapes.values() if v["etat"] in (V.OK, V.FACULTATIF))
    relues = sum(1 for x in ETAPES if x[1] in suivis)
    out = ["<h2>%d étapes prêtes sur 6</h2><p>Étapes relues par vous · %d / 6</p>" % (prets, relues) + message]
    if quand:
        out.append(
            "<p><span>Dernière vérification des connexions :</span> "
            + e(date(desk, quand.isoformat()))
            + (" <span>(à refaire)</span>" if ancien else "")
            + "</p>"
        )
    else:
        out.append("<p>Connexions jamais vérifiées.</p>")
    out.append(bouton(prefix, csrf, "verifier132", "Vérifier maintenant"))
    out.append(
        bouton(
            prefix,
            csrf,
            "chercher132",
            "Trouver un réglage",
            '<label>Rechercher un réglage<input name="terme" maxlength="80" autocomplete="off" required></label>',
        )
    )
    if data.get("faire") == "chercher132":
        q = data.get("terme", "").strip()[:80]
        res = reglages56122.chercher(desk, auth, prefix, env, ROLE, q, limite=12)
        out.append(
            "<ul>"
            + "".join(
                '<li><a href="' + e(r["lien"]) + '">' + e(r["rubrique_libelle"] + " · " + r["libelle"]) + "</a></li>"
                for r in res
            )
            + "</ul>"
            if res
            else "<p>Aucun réglage trouvé. Essayez un mot plus court.</p>"
        )
    premiere = V.prochain(etapes) or next((x[1] for x in ETAPES if x[1] not in suivis), None)
    for i, (titre, k, aide, plus) in enumerate(ETAPES):
        fait = k in suivis
        out.append(
            '<details id="etape-%s"%s><summary>%d. <span>%s</span> · <span>%s</span></summary>'
            % (k, " open" if premiere == k else "", i + 1, e(trad(i + 5, titre)), V.LIBELLES[etapes[k]["etat"]])
        )
        out.append("<ul>")
        for p in etapes[k]["points"]:
            regler = p["etat"] in (V.REGLER, V.DEFAUT) and p["rubrique"] in noms
            out.append(
                "<li><b>%s</b> %s%s</li>"
                % (
                    V.LIBELLES[p["etat"]],
                    V.point_html(p),
                    " " + lien(prefix, "/parametres?rubrique=" + p["rubrique"], "Régler") if regler else "",
                )
            )
        out.append("</ul><p>" + e(aide) + "</p>")
        if k == "messagerie":      # 5.6.133 (CFG-03) : ce que verra le destinataire, sans rien créer ni envoyer
            adresse, signature = V.exemple_brouillon(desk)
            if adresse:
                out.append(
                    "<details><summary>Voir un brouillon d’exemple</summary><p><b>De :</b> <span>%s</span><br><b>Objet :</b> <span>Message d’exemple</span></p>"
                    "<p>Madame, Monsieur, ceci est un exemple : rien n’est envoyé.</p><div>%s</div></details>" % (e(adresse), signature or "<p>Aucune signature enregistrée.</p>")
                )
        if k == "ia":
            suspendre = F.active(desk)
            out.append(
                bouton(
                    prefix,
                    csrf,
                    "lecture132",
                    "Suspendre la lecture automatique des pièces" if suspendre else "Activer la lecture automatique des pièces",
                    hidden("etat", "non" if suspendre else "oui"),
                )
            )
        for v in (k, *plus):
            if v in noms:
                out.append(lien(prefix, "/parametres?rubrique=" + v, noms[v]) + " ")
        out.append(
            bouton(
                prefix,
                csrf,
                "etape132",
                "Relu par vous. Annuler" if fait else "J’ai relu cette étape",
                hidden("cle", k) + hidden("etat", "non" if fait else "oui"),
            )
            + "</details>"
        )
    return "".join(out) + lien(prefix, "/premiers-pas", "Essayer sur un dossier fictif")


def suivi(desk, owner, prefix):
    from . import suivi_pieces56122 as S

    a = S.alertes(desk, (owner, ROLE), prefix)
    details = ["<h2>Projets Word à confronter aux pièces</h2>"]
    if a["partiel"]:
        details.append('<p role="alert">Contrôle partiel. Consultez le dossier pour vérifier les autres projets.</p>')
    for x in a["lignes"][:25]:
        details.append(
            '<p><a href="'
            + e(x["ouvrir"])
            + '">'
            + e(x["projet"])
            + "</a> · Vérifier la pièce et le projet avant toute modification.</p>"
        )
    if not a["lignes"]:
        details.append("<p>Aucun écart remonté dans les projets Word suivis.</p>")
    if len(a["lignes"]) > 25:
        details.append("<p>Liste limitée aux 25 premières alertes.</p>")
    return "".join(details) + lien(prefix, "/aujourdhui", "Ouvrir les décisions et les brouillons")


def portees(portee):
    return ["personne", "cabinet"] if portee == "cabinet" else [portee]


def corrections(desk, owner, prefix, csrf, data):
    caches = droits.masques(desk, (owner, ROLE))
    items = qualite.proposees(desk, owner, ROLE, hidden=caches)
    out = []
    if data.get("faire") == "choix132":
        obj = next((r for r in items if r["id"] == data.get("pref") and r["modifiable"]), None)
        if not obj or str(obj["version"]) != data.get("revision") or data.get("acte") not in ("appliquer", "retirer"):
            raise Stop("selection")
        if obj["portee"] == "dossier" and obj["dossier"] not in pieces.autorises(desk, owner):
            raise Stop("refus")
        param = {"version": str(obj["version"])}
        if data["acte"] == "appliquer":
            # La portée peut être réduite à la personne. Pas d'extension silencieuse à d'autres dossiers.
            if data.get("portee") not in portees(obj["portee"]) or data.get("confirme") != "oui":
                raise Stop("selection")
            param["portee"] = data["portee"]
        qualite.decider(desk, owner, ROLE, obj["id"], data["acte"], param, hidden=caches)
        out.append("<p>Décision enregistrée.</p>")
        items = qualite.proposees(desk, owner, ROLE, hidden=caches)
    out.append(
        "<h2>Mes reprises de brouillons</h2><p>La tendance reflète les modifications de texte. Elle ne mesure pas la justesse juridique.</p>"
    )
    stats = qualite.tendances(desk, owner)
    for r in stats:
        t = {"baisse": "moins de modifications", "hausse": "davantage de modifications", "stable": "stable"}.get(
            r["tendance"], "échantillon insuffisant"
        )
        out.append(
            "<p><b>%s</b> · %d utilisés et mesurés · %d non utilisés au-delà du délai de suivi · %s</p>"
            % (e(r["libelle"]), r["mesures"], r["non_utilises"], t)
        )
    if not stats:
        out.append("<p>Aucune mesure disponible.</p>")
    out.append("<h2>Préférences à examiner</h2>")
    lib = {"personne": "Moi uniquement", "dossier": "Ce dossier", "cabinet": "Tout le cabinet"}
    for r in items:
        portee = r["portee"]
        if portee not in lib:
            continue
        if portee == "dossier" and r["dossier"] not in pieces.autorises(desk, owner):
            continue
        label = lib[portee] + (" · " + pieces.autorises(desk, owner)[r["dossier"]] if portee == "dossier" else "")
        out.append("<article><h3>" + e(label) + "</h3><pre>" + e(r["texte"]) + "</pre>")
        if r["modifiable"]:
            common = hidden("pref", r["id"]) + hidden("revision", r["version"])
            accord = select(
                "portee",
                "Appliquer à",
                {v: (label if v == portee else lib[v]) for v in portees(portee)},
                portees(portee)[0],
            )
            accord += '<label><input type="checkbox" required name="confirme" value="oui"> J’ai relu cette préférence et vérifié sa portée.</label>'
            out.append(bouton(prefix, csrf, "choix132", "Appliquer", common + hidden("acte", "appliquer") + accord))
            out.append(bouton(prefix, csrf, "choix132", "Écarter", common + hidden("acte", "retirer")))
        out.append("</article>")
    if not items:
        out.append("<p>Aucune préférence en attente.</p>")
    return "".join(out) + lien(prefix, ROUTE, "Relire les exemples pour apprendre mon style")


def mission(desk, owner, prefix, csrf, data):
    from . import consignes56127 as consignes, contre_relecture56126 as adverse
    from .lecture132 import couverture

    choix = pieces.autorises(desk, owner)
    mid = data.get("affaire", "")
    travail = data.get("travail", "")
    out = [
        bouton(
            prefix,
            csrf,
            "mission132",
            "Vérifier la préparation",
            select("affaire", "Dossier", choix, mid) + select("travail", "Mission", qualite.TRAVAUX, travail),
        )
    ]
    if data.get("faire") != "mission132":
        return "".join(out)
    if mid not in choix or travail not in qualite.TRAVAUX:
        raise Stop("refus")
    ctx = qualite.contexte_redaction(desk, owner, mid, travail, hidden=droits.masques(desk, (owner, ROLE)))
    out.append(couverture(desk, owner, mid))
    out.append("<h2>Consignes du cabinet et préférences actives</h2>")
    out.append(
        "<ol>" + "".join("<li>" + e(x) + "</li>" for x in ctx["regles"]) + "</ol>"
        if ctx["regles"]
        else "<p>Aucune règle remontée. Vérifiez le mandat.</p>"
    )
    out.append("<p>Exemples proposés par le moteur de rédaction · %d</p>" % len(ctx["exemples"]))
    out.append(
        "<h3>Contrôles communs à relire</h3><p>"
        + e(consignes.REGLE_DOCUMENT)
        + "</p><p>"
        + e(consignes.REGLE_PREUVE)
        + "</p>"
    )
    out.append(
        "<p>Contre-relecture automatique des actes concernés · "
        + ("activée" if adverse.active(desk, mid) else "désactivée")
        + "</p>"
    )
    out.append(
        "<p>Vérifiez le mandat, les conflits de consignes, les délais et les limites de négociation. Cette vue ne déclenche ni rédaction ni envoi.</p>"
    )
    out.append(
        bouton(
            prefix,
            csrf,
            "pieces131",
            "Rechercher dans ce dossier",
            hidden("affaire", mid)
            + '<label>Question sur les pièces<input name="question" required maxlength="350" autocomplete="off"></label>',
        )
    )
    if mid not in pieces.autorises(desk, owner):
        raise Stop("refus")
    return "".join(out)


def pays(desk, prefix, csrf, data, owner=None):
    codes = {k: k for k in packs.codes_livres()}
    code = data.get("pays", "")
    langue = data.get("langue", "")
    tribunal = data.get("juridiction", "").strip()[:120]
    champs = select("langue", "Langue du livrable", LANGUES, langue) + select("pays", "Droit applicable", codes, code)
    champs += (
        '<label>Juridiction envisagée (facultatif)<input maxlength="120" name="juridiction" value="'
        + e(tribunal)
        + '"></label>'
    )
    out = [
        "<p>Interface · " + e(LANGUES.get(current(), current())) + " · Aperçu indépendant des réglages en service.</p>",
        bouton(prefix, csrf, "pays132", "Examiner le pack", champs),
    ]
    if data.get("faire") == "pays132":
        if code not in codes or langue not in LANGUES:
            raise Stop("selection")
        etat = packs.etat(desk, code)
        pack = etat.get("pack") or {}
        revue = pack.get("relecture") or {}
        nom = (pack.get("libelles") or {}).get(langue, code)
        out.append(
            "<h2>" + e(nom) + " · " + e(LANGUES[langue]) + "</h2><p>" + e(tribunal or "Juridiction à confirmer") + "</p>"
        )
        out.append(
            "<p>Version "
            + e(etat.get("version"))
            + " · "
            + e(pack.get("niveau", "inconnu"))
            + " · "
            + e(revue.get("statut", "à vérifier"))
            + "</p>"
        )
        out.append("<p>" + e(pack.get("description", "")) + "</p>")
        out.append(
            "<p>Contrôlez localement les règles et les échéances. Le simulateur ci-dessous exige un choix procédural distinct.</p>"
        )
        if etat.get("valide"):
            for nom, f in (pack.get("trames") or {}).items():
                if not re.fullmatch(r"trames/[\w.-]+\.txt", nom) or not isinstance(f, dict):
                    continue
                contenu = packs.piece(desk, code, nom)
                if isinstance(contenu, str) and contenu:
                    out.append(
                        "<details><summary>"
                        + e(f.get("titre", nom))
                        + "</summary><pre>"
                        + e(contenu[:5000])
                        + "</pre>"
                        + ("Extrait limité à 5 000 caractères." if len(contenu) > 5000 else "")
                        + "</details>"
                    )
        else:
            out.append('<p role="alert">Pack indisponible ou invalide.</p>')
    from .delais132 import formulaire

    return (
        "".join(out)
        + formulaire(desk, owner, prefix, csrf, data)
        + lien(prefix, "/parametres?rubrique=droit", "Régler les droits et les sources")
    )


def page(desk, owner, prefix, csrf, data, args, env, auth):
    from . import proces132

    vue = POSTS.get(data.get("faire"), args.get("section", "depart"))
    if vue not in ONGLETS:
        vue = "depart"
    nav = " ".join(
        lien(prefix, ROUTE + "?" + urlencode({"vue": "cabinet132", "section": k}), trad(i, v), k == vue)
        for i, (k, v) in enumerate(ONGLETS.items())
    )
    debut = (
        '<div class="ac129"><header><h1>'
        + e(trad(list(ONGLETS).index(vue), ONGLETS[vue]))
        + "</h1></header><nav>"
        + nav + (lien(prefix, ROUTE + "?vue=proces132", "Préparer le procès") if proces132.ouvert(desk, owner) else "")
        + "</nav><section>"
    )
    fin = (
        "</section><p>"
        + lien(prefix, ROUTE, "Mon IA")
        + lien(prefix, ROUTE + "?vue=penal", "Pénal sensible")
        + lien(prefix, "/parametres", "Paramètres")
        + "</p></div>"
    )
    try:
        if vue == "depart":
            corps = depart(desk, owner, prefix, csrf, data, env, auth)
        elif vue == "suivi":
            corps = suivi(desk, owner, prefix)
        elif vue == "qualite":
            corps = corrections(desk, owner, prefix, csrf, data)
        elif vue == "mission":
            corps = mission(desk, owner, prefix, csrf, data)
        else:
            corps = pays(desk, prefix, csrf, data, owner)
        return "200 OK", debut + corps + fin
    except (Stop, ValueError, OSError, sqlite3.Error, TypeError, KeyError):
        return (
            "422 Unprocessable Entity",
            debut
            + '<p role="alert">Action indisponible. Rechargez la page et vérifiez les droits et les choix.</p>'
            + fin,
        )

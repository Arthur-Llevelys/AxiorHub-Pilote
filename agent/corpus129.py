"""Atelier de personnalisation. Aucune donnée de configuration brute dans le jeu.

5.6.130 : source « courriels » (demande du cabinet). Seulement les courriels ENVOYÉS par le compte du cabinet dans les dossiers cochés, sans
le texte cité (``memory.authored``) ; jamais un courriel reçu, un échange entre avocats ni un exemple écarté de la mémoire des envois. Ils
passent ensuite par les mêmes filtres, la même pseudonymisation et la même relecture un par un que les autres sources."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from . import entrainement56119 as E, pseudo540
from .common import Stop, digest

CHOIX = {
    "dossiers": "Le fond des dossiers : parties, faits validés, décisions et écrits du cabinet",
    "corrections": "Corrections apprises et conservées",
    "regles": "Règles actives de style et de structure du cabinet",
    "livrables": "Documents relus des dossiers sélectionnés",
    "courriels": "Courriels envoyés par le cabinet dans les dossiers sélectionnés",
    "trames": "Trames générales fournies par AxiorHub",
}
MAX_EXEMPLES = 300  # atelier technique : relecture exemple par exemple
MAX_DOSSIERS = 1500  # « Mon IA entraînée sur mes données » : relecture écrit par écrit
# Rôles de ``memory.ALLOWED_ROLES`` admis ici : « confrere_adverse » reste dehors, les échanges entre avocats sont confidentiels.
DESTINATAIRES = {
    "client": "un client",
    "prospect": "une personne qui consulte le cabinet",
    "tiers": "un tiers",
    "juridiction": "une juridiction",
    "expert": "un expert",
    "administration": "une administration",
    "commissaire_justice": "un commissaire de justice",
    "autre_partie": "une autre partie",
}
# Vraies données (demande de l'avocat du 23 décembre 2026) : un nom, une adresse ou un site restent ; un mot de passe ou une clé, jamais.
SECRET_REEL = re.compile(
    r"(?i)(?:mot de passe|password|code d.acc[eè]s|identifiant de connexion)\s*[:=]|api[_ -]?key|bearer\s|secret[_ -]?key|jeton=|"
    r"<\|(?:im_start|im_end|endoftext)\|>|-----BEGIN "
)
SECRET = re.compile(
    r"(?i)mot de passe|password|api[_ -]?key|bearer\s|secret[_ -]?key|jeton=|https?://|<\|(?:im_start|im_end|endoftext)\|>|-----BEGIN "
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _limite(desk):
    jours = int((desk.c.get("memory") or {}).get("retention_days", 90))
    return (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat()


def _sans_signature(texte):
    """Le message jusqu'à sa formule finale : le bloc de signature (nom, téléphone, adresse, site) n'apprend rien au modèle."""
    from .style550 import CLOSING

    lignes = str(texte or "").replace("\r", "").split("\n")
    for i, ligne in enumerate(lignes):
        if ligne.rstrip() in ("--", "—"):
            lignes = lignes[:i]
            break
    for i in range(len(lignes) - 1, -1, -1):
        if CLOSING.search(lignes[i]) and len(lignes[i]) < 260:
            lignes = lignes[: i + 1]
            break
    return "\n".join(lignes).strip()


def _envois(desk):
    """(clé, dossier, texte envoyé, projet d'origine, rôle, date) de la mémoire des envois, ouverte en lecture seule."""
    base = Path(desk.c["state_dir"]) / "sent-memory.sqlite3"
    compte = desk.c.get("mail") or {}
    reglage = desk.c.get("memory") or {}
    if not base.is_file() or not compte.get("username") or not compte.get("host") or reglage.get("enabled") is False:
        return []
    db = sqlite3.connect(base.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    try:
        lignes = db.execute(
            """SELECT key,matter,body,draft,audience,sent_at FROM examples_v2 WHERE account=? AND sent_at>=?
            AND key NOT IN (SELECT key FROM excluded_examples) AND key NOT IN (SELECT key FROM forgotten) ORDER BY key""",
            (digest(compte["username"] + "@" + compte["host"]), _limite(desk)),
        ).fetchall()
    except sqlite3.OperationalError as ex:
        if "no such table" not in str(ex):
            raise
        return []
    finally:
        db.close()
    out = []
    for cle, dossier, corps, projet, liens, date in lignes:
        try:
            roles = {x[1] for x in json.loads(liens or "[]")}
        except (ValueError, TypeError, IndexError):
            continue
        dossier = str(dossier or "").rpartition("@")[0]
        corps = _sans_signature(corps)
        if dossier and len(roles) == 1 and roles <= DESTINATAIRES.keys() and corps:
            out.append((cle, dossier, corps, _sans_signature(projet), next(iter(roles)), date))
    return out


def courriels(desk, selection):
    out = []
    for cle, dossier, corps, projet, role, date in _envois(desk):
        if dossier not in selection:
            continue
        demande = "Rédige un courriel à %s, selon l’usage du cabinet." % DESTINATAIRES[role]
        if projet and projet.split() != corps.split():
            demande = "Mets ce projet de courriel à %s à l’usage du cabinet :\n%s" % (DESTINATAIRES[role], projet)
        out.append(
            dict(
                type="courriels",
                source="courriel:%s" % cle[:16],
                dossier=dossier,
                nom="Courriel envoyé",
                instruction=demande,
                sortie=corps,
                origine=[cle, dossier, date],
            )
        )
    return out


def echu(desk, origine):
    """Vrai si ce courriel n'a quitté la mémoire des envois que par sa durée de conservation : le jeu validé reste alors utilisable. Un
    courriel oublié ou écarté à la main, ou un dossier devenu réservé ou exclu, l'interdit."""
    cle, dossier, date = origine
    if date >= _limite(desk) or dossier in E._caches(desk):
        return False
    base = Path(desk.c["state_dir"]) / "sent-memory.sqlite3"
    if not base.is_file():
        return False
    db = sqlite3.connect(base.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)
    try:
        return not any(
            db.execute("SELECT 1 FROM %s WHERE key=?" % table, (cle,)).fetchone()
            for table in ("forgotten", "excluded_examples")
        )
    finally:
        db.close()


def dossiers(desk):
    """Dossiers visibles qui contiennent un document relu ou un courriel envoyé utilisable."""
    caches = E._caches(desk)
    try:
        rows = {
            r[0]
            for r in desk.db.execute("""SELECT DISTINCT matter_id FROM prepared_items5689
            WHERE review_state='reviewed' AND lifecycle='current'""")
        }
    except sqlite3.OperationalError as ex:
        if "no such table" not in str(ex):
            raise
        rows = set()
    rows |= {x[1] for x in _envois(desk)}
    return sorted(r for r in rows if isinstance(r, str) and r.strip() and r not in caches)


def regles(desk):
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='business_rules_v410'").fetchone():
        return []
    out = []
    for r in desk.db.execute("""SELECT id,instruction,rule_type,purpose FROM business_rules_v410
        WHERE scope='cabinet' AND scope_value='' AND status='active' AND rule_type IN ('style','structure')
        AND purpose IN ('all','document_drafting','mail_drafting') ORDER BY id"""):
        genre = {"all": "écrits", "document_drafting": "documents", "mail_drafting": "courriels"}[r["purpose"]]
        out.append(
            dict(
                type="regles",
                source="regle:%s" % r["id"],
                dossier="",
                nom="Règle validée",
                instruction="Rappelle une consigne de %s du cabinet pour les %s." % (r["rule_type"], genre),
                sortie=r["instruction"],
            )
        )
    return out


def fabrique(desk, choix, ids, retenus=None, origines=None, masquer=True, provenances=None, simple=False):
    """Pas de fichier de corpus avant la validation. ``retenus`` : seulement ces exemples (contrôle d'un jeu déjà validé, qui ne doit pas
    échouer parce qu'un nouveau courriel est parti ou qu'un autre document a été relu entre-temps). ``origines`` : dictionnaire rempli avec
    l'envoi d'où vient chaque exemple de courriel ; ``provenances`` : avec (dossier, source, nom) de chaque exemple, pour la relecture.
    ``masquer`` : False pour l'IA du cabinet, qui apprend les vraies données et ne quitte pas le cabinet."""
    if not choix or not set(choix) <= set(CHOIX):
        raise Stop("sources")
    if {"livrables", "courriels", "dossiers"} & set(choix):
        from .dossiers130 import disponibles

        connus = set(disponibles(desk)) if "dossiers" in choix else set()
        if not ids or (retenus is None and not set(ids) <= set(dossiers(desk)) | connus):
            raise Stop("dossiers")
    if retenus is not None and set(ids) & E._caches(desk):
        raise Stop("dossiers")
    from .corrections56119 import _memoire_active, dossier_pseudo

    if set(choix) - {"trames"} and not _memoire_active(desk):
        raise Stop("memoire")
    rows = []
    for source in sorted(set(choix)):
        if source == "regles":
            rows.extend(regles(desk))
        elif source == "dossiers":
            from .dossiers130 import collecter

            rows.extend(collecter(desk, set(ids), enrichir=False) if simple else collecter(desk, set(ids)))
        elif source == "livrables":
            if "dossiers" not in choix:  # les écrits relus y sont déjà, partie par partie
                rows.extend(E.collecter_livrables(desk, selection=set(ids)))
        elif source == "courriels":
            rows.extend(courriels(desk, set(ids)))
        else:
            rows.extend(E.COLLECTEURS[source](desk))
    if len(rows) > 6000:
        raise Stop("limite")
    gardes, exclus = E.exclure(desk, rows)
    known = pseudo540.known_entities(desk.c, frais=True) if masquer else []
    noms = [str(t[0]) for t in known if t and len(str(t[0])) >= 3]
    counts = Counter(exclus)
    corpus = {}
    affaires = {}
    if not masquer and "courriels" in choix:
        from .dossiers130 import noms as noms_dossiers

        affaires = noms_dossiers(desk)
    plafond = MAX_EXEMPLES if masquer else MAX_DOSSIERS
    for x in gardes:
        q, a = x["instruction"].strip(), x["sortie"].strip()
        if x["type"] == "courriels" and x.get("dossier") in affaires:  # l'IA du cabinet rattache le courriel à son dossier
            q = "Dossier %s. %s" % (affaires[x["dossier"]], q)
        if not q or not a or len(q) + len(a) > 12000 or (SECRET if masquer else SECRET_REEL).search(q + "\n" + a):
            counts["vide, trop long, lien ou secret potentiel"] += 1
            continue
        if masquer:
            # Un dictionnaire temporaire par exemple, jamais écrit ni transmis au modèle.
            ps = pseudo540.Pseudonymizer(known=known, montants=True)
            q, a = ps.text(q), ps.text(a)
            if E.controle_final(desk, [q, a], connus=noms) or E.masquage56120.contient(q + "\n" + a):
                counts["identifiant résiduel"] += 1
                continue
        messages = [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
        key = sha(encode(" ".join(a.casefold().split())))
        if retenus is not None and key not in retenus:
            continue
        if key in corpus:
            counts["réponse en double"] += 1
            continue
        # La provenance reste uniquement en mémoire pour cloisonner le lot témoin.
        group = key
        if x.get("dossier"):
            # Les corrections ont déjà l'empreinte du dossier, les livrables son identifiant.
            group = x["dossier"] if x["type"] == "corrections" else dossier_pseudo(desk, x["dossier"])
        corpus[key] = (group, x["type"], messages)
        if origines is not None and x.get("origine"):
            origines[key] = x["origine"]
        if provenances is not None:
            provenances[key] = (x.get("dossier") or "", x["source"] if x["type"] == "dossiers" else x["type"], x.get("nom") or "")
        if len(corpus) > plafond:
            raise Stop("limite" if masquer else "limite_dossiers")
    if not corpus and retenus is None:
        raise Stop("vide")
    return corpus, dict(counts)


def partage(corpus, retenus):
    if not retenus or not set(retenus) <= corpus.keys():
        raise Stop("selection")
    groupes = sorted({corpus[k][0] for k in retenus}, key=lambda x: sha(x.encode()))
    reserve = set(groupes[::10]) if len(groupes) > 1 else set()
    jeu = {"train": [], "test": []}
    for k in sorted(set(retenus)):
        groupe, _, messages = corpus[k]
        jeu["test" if groupe in reserve else "train"].append({"messages": messages})
    return {f: b"".join(encode(x) + b"\n" for x in lignes) for f, lignes in jeu.items()}


def empreinte(corpus):
    return sha(encode(corpus))

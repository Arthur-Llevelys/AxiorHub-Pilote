"""Proposition expérimentale pour les factures de forme F2026-031 ou FAC-2026/031.
Aucune opération réseau, aucun accès disque. Le périmètre et les droits restent à la charge de l'appelant.
"""

import re
import unicodedata

# Alphabet latin, quatre chiffres d'année et un suffixe de 2 à 10 chiffres.
# Ne pas accepter de préfixe, suffixe, révision ou numéro imbriqué par inadvertance.
REF = re.compile(r"(?<![\w/-])([A-Z]{1,8})-?((?:19|20)\d{2})\s*([/-])\s*(\d{2,10})(?![\w/-]|\.\d)")
FACTURE = re.compile(r"\b(?:FACTURES?|AVOIRS?|INVOICES?|FACTURAS?|RECHNUNG(?:EN)?|LASKU[T]?)\b")


def normaliser(texte):
    t = unicodedata.normalize("NFKC", texte).upper()
    return re.sub("[‐‑‒–—−]", "-", t)


MAL_LU = re.compile(r"(?<![\dOoIl|])[\dOoIl|]{2,}(?![^\W_])")
CHIFFRES = str.maketrans("OoIl|", "00111")


def chiffres(texte):
    """5.6.132 : nombres dont un scan a pris un zéro ou un un pour une lettre (« F2O26-O31 » → « F2026-031 »). Il faut au moins un vrai chiffre
    dans le groupe, rien d'autre n'est touché. Sert à chercher et à comparer ; le texte montré reste celui du scan."""
    return MAL_LU.sub(lambda m: m.group(0).translate(CHIFFRES) if re.search(r"\d", m.group(0)) else m.group(0), str(texte or ""))


def references(texte):
    return {m.groups() for m in REF.finditer(normaliser(texte))}


def selection(question, passages):
    """Sépare les pièces candidates de celles à vérifier. Ne jamais utiliser les secondes comme preuve."""
    refs = references(question)
    lignes = list(passages)
    if not FACTURE.search(normaliser(question)) or not refs:
        return dict(etat="hors_format", preuves=[], a_verifier=lignes)
    if len(refs) > 1:
        return dict(etat="plusieurs_references", preuves=[], a_verifier=lignes)
    preuves = []
    autres = []
    for p in lignes:
        texte = p.get("extrait") or ""
        if isinstance(texte, str) and references(texte) == refs:
            preuves.append(p)
        else:
            autres.append(p)
    return dict(
        etat="passages_candidats" if preuves else "aucune_preuve",
        preuves=preuves,
        a_verifier=autres,
    )

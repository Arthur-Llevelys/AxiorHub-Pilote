"""5.6.117 (lot B, B2) : état de lecture de chaque document d'un dossier — reçu, en lecture, OCR nécessaire, indexé, lecture partielle, erreur.

Décision (cahier 5.6.117, B2) : aucune nouvelle table. L'état se déduit, à la lecture, de ce que l'indexation et l'analyse enregistrent déjà :

- ``documents.sqlite3`` (``index.DocumentIndex``) : table ``docs`` (texte extrait, version, erreur d'extraction), ``knowledge_chunks``
  (couverture partielle signalée par ``meta.coverage``), ``inventory_seen`` / ``inventory_scans`` (fichiers vus par l'inventaire en cours) ;
- ``desk.sqlite3`` : travaux d'indexation ou d'analyse du dossier en cours (``jobs``), et la couverture de ``dossier5624`` reste la référence
  de « Ce qui a été lu » (ce module ne la remplace pas : il la détaille document par document).

États (un seul par document, du plus bloquant au plus complet) :
- **Reçu** : vu dans le stockage par l'inventaire, pas encore lu ;
- **En lecture** : vu et pas encore lu alors qu'une indexation ou une analyse du dossier est en cours ;
- **OCR nécessaire** : scan ou image sans texte (OCR absent ou désactivé sur ce poste), ou PDF dont aucune page n'a de texte ;
- **Indexé** : texte extrait et indexé en entier ;
- **Lecture partielle** : texte extrait, mais une partie manque (pages sans texte, index limité) — dit précisément quand c'est possible ;
- **Erreur** : lecture impossible (format non pris en charge, fichier trop gros, protégé, abîmé…), avec le motif en français.

Signalements (``signalements``), jamais présentés comme une lecture complète : pages sans texte, tableaux lus comme du texte (colonnes à
vérifier), classeur dont seules les valeurs enregistrées sont lues, annexes citées dans le document mais absentes du texte lu.

``lisible(etat)`` dit si un document peut fonder une réponse « absent des documents lus » : seulement « Indexé ». Une lecture partielle ou un
document non lu ne permet jamais de conclure à l'absence d'une clause (``revue56117``). Lecture seule : aucune écriture, aucun réseau.
"""
from pathlib import PurePosixPath
import json
import re
import sqlite3

ETATS = {'recu': 'Reçu', 'en_lecture': 'En lecture', 'ocr_necessaire': 'OCR nécessaire', 'indexe': 'Indexé',
         'lecture_partielle': 'Lecture partielle', 'erreur': 'Erreur'}
AIDES = {'recu': 'Le fichier est dans le dossier mais n’a pas encore été lu. Lancez « Analyser le dossier » pour le lire.',
         'en_lecture': 'Lecture en cours : le document sera disponible à la fin de l’analyse du dossier.',
         'ocr_necessaire': 'Document scanné ou image sans texte : il faut une reconnaissance de caractères (OCR) pour le lire.',
         'indexe': 'Texte extrait et lu en entier.',
         'lecture_partielle': 'Une partie du document n’a pas été lue : aucune conclusion d’absence n’est tirée de ce document.',
         'erreur': 'Le document n’a pas pu être lu.'}
LISIBLES = ('indexe', 'lecture_partielle')     # un texte existe (une réponse peut s'y appuyer)
COMPLETS = ('indexe',)                         # seul un document lu en entier permet de dire « absent des documents lus »
_OCR = ('pdf_scan_ocr_necessaire', 'pdf_scan_ocr_necessaire_installer_poppler_et_tesseract', 'ocr_desactive', 'page_pdf_sans_texte_exploitable',
        'document_sans_texte_exploitable', 'aucun_texte_lisible')
MOTIFS = {
    'pdf_scan_ocr_necessaire': 'PDF scanné : la reconnaissance de caractères est désactivée',
    'pdf_scan_ocr_necessaire_installer_poppler_et_tesseract': 'PDF scanné : les outils de lecture des scans ne sont pas installés sur ce poste',
    'ocr_desactive': 'image : la reconnaissance de caractères est désactivée',
    'page_pdf_sans_texte_exploitable': 'une page du PDF n’a donné aucun texte, même par reconnaissance de caractères',
    'document_sans_texte_exploitable': 'aucun texte exploitable',
    'aucun_texte_lisible': 'aucun texte lisible (scan sans texte ou page vide)',
    'piece_trop_volumineuse': 'fichier trop volumineux pour être lu',
    'archive_decompressee_trop_grosse': 'document trop volumineux une fois décompressé',
    'pdf_trop_long_ou_protege': 'PDF trop long ou protégé par un mot de passe',
    'document_trop_long_pour_analyse': 'document trop long pour la lecture ordinaire (à lire par la lecture des longs documents)',
    'temps_extraction_depasse': 'lecture interrompue : temps de lecture dépassé',
    'document_office_non_lisible': 'document Word, OpenDocument ou Excel abîmé ou non lisible',
    'pdf_illisible': 'PDF abîmé ou non lisible',
    'extracteur_pdf_absent_installer_poppler': 'outil de lecture des PDF absent sur ce poste',
    'extracteur_absent_ou_delai_depasse': 'outil de lecture absent ou trop lent',
    'extraction_locale_echouee': 'la lecture du fichier a échoué',
    'texte_extrait_trop_long': 'texte extrait trop long',
    'representation_secondaire_de_correspondance': 'copie de lecture d’un courriel déjà conservé',
    'index_limite': 'document très long : seule une partie a été indexée',
}
_TABLEAU = re.compile(r'\S {3,}\S.* {3,}\S')
_ANNEXE = re.compile(r'\b(?:annexe|appendice)\s+(?:n[°o]\s*)?([0-9]{1,3}|[IVXL]{1,6}|[A-Z])\b', re.IGNORECASE)
_PAGE = re.compile(r'\[Page (\d+)\]\n?')


def motif_lisible(code):
    code = str(code or '').split(':')[0]
    if code.startswith('format_a_convertir'):
        return 'format non pris en charge (à convertir en PDF ou en Word)'
    if not code:
        return ''
    if code in MOTIFS:
        return MOTIFS[code]
    try:
        from .dossier5624 import motif_lisible as ml
        return ml(code)
    except Exception:   # noqa: BLE001
        return code.replace('_', ' ')


def _index(desk, index=None):
    if index is not None:
        return index, False
    from .index import DocumentIndex
    return DocumentIndex(desk.c['state_dir']), True


def analyse_en_cours(desk, mid):
    """Vrai si une indexation ou une analyse du dossier est en file ou en cours (lecture seule de la file des travaux)."""
    try:
        return bool(desk.db.execute("SELECT 1 FROM jobs WHERE kind IN ('index','analyser_dossier5624') AND status IN ('pending','running') "
                                    "AND json_extract(args,'$.matter')=? LIMIT 1", (str(mid),)).fetchone())
    except sqlite3.Error:
        return False


def pages(texte):
    """[(numéro, texte de la page)] d'après les marques ``[Page N]`` ; [] pour un texte sans pages."""
    marques = list(_PAGE.finditer(texte or ''))
    return [(int(m.group(1)), texte[m.end():marques[i + 1].start() if i + 1 < len(marques) else len(texte)]) for i, m in enumerate(marques)]


def signalements(texte, chemin):
    """Limites de lecture repérées dans le texte extrait (jamais une preuve de lecture complète) : liste de ``{code, libelle}``."""
    out = []
    texte = str(texte or '')
    vides = [n for n, t in pages(texte) if len(t.strip()) < 30 and t.strip() != '[Page blanche]']   # 5.6.132 : une page blanche n'est pas une lecture manquante
    if vides:
        liste = ', '.join(str(n) for n in vides[:12]) + (' …' if len(vides) > 12 else '')
        out.append({'code': 'pages_sans_texte', 'libelle': 'Page%s sans texte lu : %s (scan probable, OCR nécessaire)' % ('s' if len(vides) > 1 else '', liste)})
    ext = PurePosixPath(str(chemin or '')).suffix.lower()
    if ext in ('.xlsx', '.csv'):
        out.append({'code': 'classeur', 'libelle': 'Classeur : seules les valeurs enregistrées sont lues (formules non recalculées, mise en forme ignorée)'})
    else:
        lignes = [l for l in texte.splitlines() if _TABLEAU.search(l) or l.count('\t') >= 2]
        if len(lignes) >= 3:
            out.append({'code': 'tableaux', 'libelle': 'Tableau repéré : lu comme du texte, l’alignement des colonnes est à vérifier'})
    citees, presentes = set(), set()
    for m in _ANNEXE.finditer(texte):
        cle = m.group(1).upper()
        debut_ligne = texte.rfind('\n', 0, m.start()) + 1
        if texte[debut_ligne:m.start()].strip() == '':     # « ANNEXE 2 » en début de ligne : l'annexe elle-même figure dans le texte
            presentes.add(cle)
        else:
            citees.add(cle)
    manquantes = sorted(citees - presentes)
    if manquantes:
        pluriel = 's' if len(manquantes) > 1 else ''
        out.append({'code': 'annexes_non_lues', 'libelle': 'Annexe%s citée%s mais absente%s du texte lu : %s' % (
            pluriel, pluriel, pluriel, ', '.join(manquantes[:10]))})
    return out


def _etat(error, texte, partiel, avec_texte):
    """(état, motif lisible) d'un document lu (ligne de ``docs``)."""
    code = str(error or '').split(':')[0]
    if code:
        if code in _OCR or 'ocr' in code:
            return 'ocr_necessaire', motif_lisible(code)
        return 'erreur', motif_lisible(code)
    if not avec_texte:
        return 'ocr_necessaire', motif_lisible('aucun_texte_lisible')
    if partiel:
        return 'lecture_partielle', motif_lisible('index_limite')
    vides = [n for n, t in pages(texte) if len(t.strip()) < 30 and t.strip() != '[Page blanche]']   # 5.6.132 : une page blanche n'est pas une lecture manquante
    if vides and len(vides) == len(pages(texte)):
        return 'ocr_necessaire', motif_lisible('aucun_texte_lisible')
    if vides:
        return 'lecture_partielle', 'page%s %s sans texte lu' % ('s' if len(vides) > 1 else '', ', '.join(str(n) for n in vides[:12]))
    return 'indexe', ''


def etats_dossier(desk, mid, index=None, chemins=None, avec_signalements=True):
    """État de chaque document du dossier : ``{chemin: {chemin, nom, etat, libelle, aide, motif, version, signalements, lisible, complet}}``.
    ``chemins`` borne la lecture des textes (signalements) aux documents affichés."""
    mid = str(mid or '')
    index, ferme = _index(desk, index)
    try:
        docs = index.db.execute('SELECT path, etag, modified, error, LENGTH(text) FROM docs WHERE matter=? ORDER BY path', (mid,)).fetchall()
        partiels = {}
        for path, meta in index.db.execute("SELECT path, MAX(meta) FROM knowledge_chunks WHERE matter=? AND kind='document' GROUP BY path", (mid,)):
            try:
                partiels[path] = (json.loads(meta or '{}') or {}).get('coverage') == 'partial'
            except (ValueError, AttributeError):
                partiels[path] = False
        try:
            vus = [r[0] for r in index.db.execute('SELECT DISTINCT path FROM inventory_seen WHERE matter=?', (mid,))]
        except sqlite3.Error:
            vus = []
        voulus = set(chemins) if chemins is not None else None
        out = {}
        for path, etag, modified, error, longueur in docs:
            texte = ''
            if voulus is None or path in voulus:
                if avec_signalements or (longueur and not error):
                    row = index.db.execute('SELECT text FROM docs WHERE matter=? AND path=?', (mid, path)).fetchone()
                    texte = str(row[0] or '') if row else ''
            etat, motif = _etat(error, texte, partiels.get(path, False), bool(longueur))
            if str(error or '').startswith('representation_secondaire_de_correspondance'):
                continue                                       # copie de lecture d'un courriel déjà conservé : pas un document à revoir
            out[path] = {'chemin': path, 'nom': PurePosixPath(path).name, 'etat': etat, 'libelle': ETATS[etat], 'aide': AIDES[etat], 'motif': motif,
                         'version': str(etag or modified or ''), 'signalements': signalements(texte, path) if (avec_signalements and texte) else [],
                         'lisible': etat in LISIBLES, 'complet': etat in COMPLETS}
        en_cours = analyse_en_cours(desk, mid) if any(p not in out for p in vus) else False
        for path in vus:
            if path in out:
                continue
            from .correspondances5643 import secondary_representation
            if secondary_representation(path):
                continue
            etat = 'en_lecture' if en_cours else 'recu'
            out[path] = {'chemin': path, 'nom': PurePosixPath(path).name, 'etat': etat, 'libelle': ETATS[etat], 'aide': AIDES[etat], 'motif': '',
                         'version': '', 'signalements': [], 'lisible': False, 'complet': False}
        return dict(sorted(out.items(), key=lambda kv: kv[1]['nom'].lower()))
    finally:
        if ferme:
            try:
                index.db.close()
            except Exception:   # noqa: BLE001
                pass


def etat_document(desk, mid, chemin, index=None):
    """État d'un seul document (même règle) ; un fichier jamais vu par l'inventaire est « Reçu »."""
    etats = etats_dossier(desk, mid, index, chemins=[chemin])
    if chemin in etats:
        return etats[chemin]
    return {'chemin': chemin, 'nom': PurePosixPath(str(chemin)).name, 'etat': 'recu', 'libelle': ETATS['recu'], 'aide': AIDES['recu'], 'motif': '',
            'version': '', 'signalements': [], 'lisible': False, 'complet': False}


def lisible(etat):
    return etat in LISIBLES


def complet(etat):
    return etat in COMPLETS

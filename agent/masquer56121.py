"""5.6.121 (lot MP) : page « Masquer une pièce » (Toutes les fonctions) — traitement sur le poste ou le serveur du cabinet, rien n'est envoyé ailleurs.

Deux parcours :
1. **Masquer une pièce** (Word, Excel, PDF, image PNG ou JPEG, ou texte collé) : détection par le moteur existant (``pseudo540`` : noms connus
   du cabinet, civilités, sociétés, courriels, téléphones, adresses, IBAN, NIR, SIREN/SIRET, NAS, NEQ… — familles française et québécoise
   toujours cumulées, ``masquage56120``), **dictionnaire du cabinet** (toujours masqué), **liste d'exceptions** (jamais masquée : nom du
   cabinet, juridictions…), catégories supplémentaires au choix (dates, montants) ; **relecture** élément par élément (accepter, refuser,
   ajouter à la main) ; **copie masquée** :
   - Word : texte remplacé dans les morceaux de texte eux-mêmes (mise en forme gardée), en-têtes, pieds, notes, commentaires, texte supprimé
     des modifications suivies, champs, attributs (auteurs, liens) et propriétés du document (auteur effacé) ;
   - Excel : chaînes partagées, chaînes en ligne, commentaires, propriétés ;
   - PDF : **réellement caviardé** : avec l'outil de rendu (Poppler), chaque page est rendue en image, les zones des éléments (mots du PDF
     ou mots lus par l'OCR) sont noircies et le PDF est **aplati** (images seules, aucun texte sous les rectangles) ; sans outil de rendu,
     les affichages de texte qui portent un élément sont **retirés** du contenu des pages et remplacés par des rectangles noirs, les images
     des scans sont noircies sur le texte reconnu, et annotations, formulaires, signets, pièces incorporées et métadonnées sont retirés ;
   - image : rectangles noirs sur le texte reconnu par l'OCR local.
   **Contrôle final** : le texte de la copie est relu (extraction) ; s'il contient encore un élément accepté, la copie est refusée.
   La **table de correspondance** (marqueur → valeur réelle) est rangée au dossier, **chiffrée** (clé du coffre du serveur), et exportable.
2. **Remettre les noms dans un Word** renvoyé par un outil extérieur : marqueurs exacts remplacés par les valeurs de la table du dossier,
   mise en forme conservée ; marqueurs inconnus ou modifiés (casse, espace, crochet) **signalés, jamais devinés**.

Garde-fous : « relisez la copie avant de la transmettre » ; la copie ne remplace jamais la pièce d'origine (téléchargement seulement) ;
journal (qui, quand, quelle pièce, combien d'éléments par catégorie, jamais les valeurs) relié au relevé « ce qui part » (``releve56121``).
Détecteur local supplémentaire : point d'extension ``DETECTEURS`` (GLiNER2, désactivé ; rien n'est téléchargé sans l'accord de l'avocat).
Aucune nouvelle dépendance : zipfile, pypdf embarqué, Poppler et Tesseract déjà employés par l'OCR des pièces.
"""
import base64
import binascii
from datetime import datetime, timezone
import difflib
from html import escape as e
import hashlib
import io
import json
import math
import re
import secrets
import unicodedata
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from .common import Stop

PREFIXE = 'm56121/masquer/'
ROLES = ('administrateur', 'avocat', 'assistant')
LECTURES = ('etat', 'tables', 'table-export')
ECRITURES = ('analyser', 'produire', 'remettre', 'listes')
MAX_OCTETS = 14_000_000      # une fois en base64 dans le JSON : sous la limite de 20 Mo du serveur
MAX_CORPS = 20_000_000
MAX_TEXTE = 400_000
MAX_ELEMENTS = 2000
MAX_LISTE = 500
FORMATS = {'.docx': 'word', '.xlsx': 'excel', '.pdf': 'pdf', '.png': 'image', '.jpg': 'image', '.jpeg': 'image', '.txt': 'texte', '.md': 'texte',
           '.csv': 'texte'}
TYPES = {'word': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
         'excel': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'pdf': 'application/pdf', 'image': 'image/png',
         'texte': 'text/plain; charset=utf-8'}
CATEGORIES = ('PERSONNE', 'SOCIETE', 'ADRESSE', 'COURRIEL', 'TELEPHONE', 'IBAN', 'NUMERO', 'DATE_NAISSANCE', 'REFERENCE', 'DOSSIER', 'IDENTIFIANT',
              'LIEU', 'DATE', 'MONTANT')
LIBELLES = {'PERSONNE': 'Personne', 'SOCIETE': 'Société', 'ADRESSE': 'Adresse', 'COURRIEL': 'Courriel', 'TELEPHONE': 'Téléphone', 'IBAN': 'IBAN',
            'NUMERO': 'Numéro', 'DATE_NAISSANCE': 'Date de naissance', 'REFERENCE': 'Référence', 'DOSSIER': 'Dossier', 'IDENTIFIANT': 'Identifiant',
            'LIEU': 'Lieu', 'DATE': 'Date', 'MONTANT': 'Montant'}
SUPPLEMENTAIRES = ('DATE', 'MONTANT')
PAYS = {'FR': ('France', 'NIR, SIREN, SIRET, IBAN, téléphone français'), 'CA-QC': ('Québec et Canada', 'NAS, NEQ, NE fédéral, RAMQ, permis, code postal, téléphone nord-américain'),
        'FR+CA': ('France et Québec', 'tous les identifiants des deux familles')}
AVERTISSEMENT = ('Relisez la copie masquée avant de la transmettre : la détection n’est pas parfaite (nom inconnu du cabinet, écriture manuscrite, '
                 'logo, tampon, mot mal lu). La copie ne remplace jamais la pièce d’origine, qui reste inchangée.')
LOCAL = 'Tout est traité sur ce poste ou sur le serveur du cabinet : rien n’est envoyé ailleurs, aucune IA externe n’intervient.'
# 5.6.121 (§ 9.10) : point d'extension d'un détecteur local supplémentaire. DÉSACTIVÉ ; aucun adaptateur livré ; rien n'est téléchargé. Le
# modèle (≈ 460 Mo) ne se télécharge qu'avec l'accord exprès de l'avocat, après évaluation (rappel, précision, temps par page).
DETECTEURS = {'gliner2': {'libelle': 'GLiNER2 (ONNX, local, second filet)', 'modele': 'yethdev/gliner2-pii-onnx', 'licence': 'Apache-2.0',
                          'taille': 'environ 460 Mo', 'module': 'onnxruntime'}}
MESSAGES = {
    'masquer56121_format': 'Format non pris en charge : déposez un Word (.docx), un Excel (.xlsx), un PDF, une image PNG ou JPEG, ou collez du texte. '
                           'Un ancien Word (.doc) s’enregistre d’abord en .docx.',
    'masquer56121_vide': 'Déposez une pièce ou collez du texte.',
    'masquer56121_trop_gros': 'La pièce dépasse 14 Mo : découpez-la ou réduisez-la.',
    'masquer56121_illisible': 'La pièce n’a pas pu être lue (fichier abîmé ou d’un autre format que son extension).',
    'masquer56121_chiffre': 'La pièce est protégée par un mot de passe ou chiffrée : enregistrez-en une copie sans protection, puis recommencez.',
    'masquer56121_ocr_absent': 'La lecture locale des images (Tesseract) n’est pas installée sur ce poste : l’image ou le scan ne peut pas être masqué.',
    'masquer56121_outil_rendu': 'Ce PDF ou cette image JPEG demande l’outil de rendu local (Poppler), absent de ce poste : rien n’a été produit. '
                                'Convertissez l’image en PNG, ou traitez la pièce sur le serveur du cabinet.',
    'masquer56121_pdf_image': 'Ce PDF contient une image de page (scan) qu’AxiorHub ne peut pas modifier sans l’outil de rendu local (Poppler) : rien '
                              'n’a été produit. Traitez-le sur le serveur du cabinet.',
    'masquer56121_residu': 'Contrôle final : un élément accepté figure encore dans la copie (texte que le masquage n’a pas atteint). Aucune copie n’a '
                           'été produite. Signalez la pièce à l’administrateur.',
    'masquer56121_sans_texte': 'Aucun texte n’a été trouvé dans la pièce (image sans écriture lisible ?) : il n’y a rien à masquer automatiquement.',
    'masquer56121_element': 'Élément invalide : 2 à 200 caractères, et une catégorie de la liste.',
    'masquer56121_trop_elements': 'Trop d’éléments pour une seule pièce (2 000 au plus).',
    'masquer56121_table': 'Table de correspondance introuvable (ou d’un dossier qui ne vous est pas ouvert).',
    'masquer56121_dossier': 'Dossier introuvable (ou qui ne vous est pas ouvert).',
    'masquer56121_word': 'Remettre les noms : déposez un document Word (.docx).',
    'masquer56121_cle': 'Le coffre chiffré du serveur n’est pas disponible : la table de correspondance n’a pas été enregistrée, et aucune copie n’a '
                        'été produite.',
    'masquer56121_listes': 'Listes invalides : une entrée par ligne, 2 à 200 caractères, 500 entrées au plus par liste.',
    'masquer56121_role': 'Action réservée aux avocats et à l’administrateur du cabinet.',
    'masquer56121_requete': 'Demande invalide.',
}
STATUTS = {'masquer56121_table': '404 Not Found', 'masquer56121_dossier': '404 Not Found', 'masquer56121_trop_gros': '413 Payload Too Large',
           'masquer56121_role': '403 Forbidden'}
SCHEMA = ("CREATE TABLE IF NOT EXISTS masquer56121_tables(id TEXT PRIMARY KEY, cree TEXT NOT NULL, compte TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '', "
          "piece TEXT NOT NULL DEFAULT '', format TEXT NOT NULL DEFAULT '', elements INTEGER NOT NULL DEFAULT 0, categories TEXT NOT NULL DEFAULT '{}', "
          "chiffre TEXT NOT NULL);\n"
          'CREATE INDEX IF NOT EXISTS masquer56121_tables_matter ON masquer56121_tables(matter, cree);\n')
CLE_LISTES = 'masquer56121:listes'
# Export du cabinet (``export5688``) : jamais de table de correspondance (valeurs réelles) ; chacune s'exporte à la demande depuis la page.
EXPORT_EXCLUES = (('masquer56121_tables', 'Tables de correspondance chiffrées (valeurs réelles) : jamais dans un export ; chacune s’exporte à la '
                   'demande depuis « Masquer une pièce ».'),)


def ensure_schema(desk):
    for ligne in SCHEMA.strip().split(';\n'):
        if ligne.strip():
            desk.db.execute(ligne)


def _maintenant():
    return datetime.now(timezone.utc).isoformat()


# ================================================================================================ texte : pliage, motifs
def plier(texte):
    """Minuscules, sans accent, espaces réduits : comparaison des éléments et contrôle final."""
    t = unicodedata.normalize('NFKD', str(texte or ''))
    t = ''.join(c for c in t if not unicodedata.combining(c)).casefold()
    return re.sub(r'\s+', ' ', t).strip()


def _compact(texte):
    return re.sub(r'\W+', '', plier(texte))


def _motif_forme(forme):
    morceaux = [re.escape(x) for x in str(forme).split()]
    return r'\s+'.join(morceaux)


def _regex(formes):
    formes = sorted({str(f) for f in formes if f and str(f).strip()}, key=lambda x: (-len(x), x))
    if not formes:
        return None
    return re.compile(r'(?<![\w])(?:%s)(?![\w])' % '|'.join(_motif_forme(f) for f in formes), re.IGNORECASE)


DATES = re.compile(r'(?<![\w/.-])(?:\d{1,2}[/.-]\d{1,2}[/.-](?:\d{4}|\d{2})|\d{4}-\d{2}-\d{2}|(?:1er|\d{1,2})\s+(?:janvier|février|fevrier|mars|avril|mai|juin|'
                   r'juillet|août|aout|septembre|octobre|novembre|décembre|decembre)\s+\d{4})(?![\w/])', re.IGNORECASE)
MONTANTS = re.compile(r'(?<![\w,.])\d{1,3}(?:[  .]\d{3})*(?:,\d{1,2})?\s?(?:€|euros?\b|EUR\b|\$|CAD\b|dollars?\b)', re.IGNORECASE)


# ================================================================================================ détection
def _config(desk):
    from .model import pseudo_sources
    return pseudo_sources(desk.c)


_JETON_DIFF = re.compile(r'\[[A-Z_]+_\d+\]|\w+|\s+|[^\w\s]', re.UNICODE)
_MARQUEUR_P540 = re.compile(r'\[([A-Z_]+)_\d+\]')


def _formes_pseudo(ps, ligne):
    """(forme d'origine, catégorie) des passages que ``pseudo540`` remplace dans une ligne : alignement par jetons (un marqueur n'est
    jamais égal à un mot d'origine, les passages remplacés se lisent donc d'un seul tenant)."""
    sortie = ps.text(ligne)
    if sortie == ligne:
        return []
    a, b = _JETON_DIFF.findall(ligne), _JETON_DIFF.findall(sortie)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        origine = ''.join(a[i1:i2]).strip()
        marques = [m.group(1) for m in map(_MARQUEUR_P540.fullmatch, b[j1:j2]) if m]
        if not origine or not marques:
            continue
        if len(marques) == 1:
            out.append((origine, marques[0]))
            continue
        colle = [x for x in re.split(r'\[[A-Z_]+_\d+\]', ''.join(b[j1:j2])) if x.strip()]
        morceaux = [origine]
        for c in colle:
            suite = []
            for m in morceaux:
                suite += [x for x in m.split(c) if x.strip()]
            morceaux = suite
        if len(morceaux) == len(marques):
            out += [(m.strip(), c) for m, c in zip(morceaux, marques)]
        else:
            out.append((origine, marques[0]))
    return out


def _ident(forme):
    return 'e' + hashlib.sha1(plier(forme).encode('utf-8')).hexdigest()[:12]


def detecter(config, texte, dictionnaire=(), exceptions=(), supplementaires=(), detecteur=None):
    """Éléments proposés à la relecture : [{id, texte, categorie, origine, occurrences}]. ``dictionnaire`` : [(texte, catégorie)] toujours
    masqués ; ``exceptions`` : textes jamais masqués (un élément qui n'apparaît qu'à l'intérieur d'une exception est retiré)."""
    from .pseudo540 import Pseudonymizer
    texte = str(texte or '')[:MAX_TEXTE]
    ps = Pseudonymizer(config or {})
    trouves = {}

    def ajouter(forme, categorie, origine):
        forme = re.sub(r'\s+', ' ', str(forme or '')).strip(' \t\n.,;:()«»"\'')
        if not 2 <= len(forme) <= 200 or not re.search(r'\w', forme):
            return
        cle = plier(forme)
        if cle not in trouves:
            trouves[cle] = {'id': _ident(forme), 'texte': forme, 'categorie': categorie if categorie in CATEGORIES else 'IDENTIFIANT', 'origine': origine}
        elif origine == 'dictionnaire':
            trouves[cle].update(categorie=categorie if categorie in CATEGORIES else trouves[cle]['categorie'], origine=origine)
    for ligne in texte.splitlines():
        if not ligne.strip():
            continue
        for forme, cat in _formes_pseudo(ps, ligne):
            ajouter(forme, {'DOSSIER': 'REFERENCE', 'CHEMIN': 'IDENTIFIANT'}.get(cat, cat), 'detecte')
    for forme, cat in dictionnaire or ():
        rx = _regex([forme])
        for m in (rx.finditer(texte) if rx else ()):
            ajouter(m.group(0), cat, 'dictionnaire')
    if 'DATE' in (supplementaires or ()):
        for m in DATES.finditer(texte):
            ajouter(m.group(0), 'DATE', 'categorie')
    if 'MONTANT' in (supplementaires or ()):
        for m in MONTANTS.finditer(texte):
            ajouter(m.group(0), 'MONTANT', 'categorie')
    for forme, cat in (detecteur(texte) if detecteur else ()):
        ajouter(forme, cat, 'detecteur_local')
    # exceptions : jamais masquées (sauf une entrée du dictionnaire, qui prime : choix exprès du cabinet)
    rx_exc = _regex(exceptions or ())
    hors_exceptions = rx_exc.sub(' ', texte) if rx_exc else texte
    plis_exc = {plier(x) for x in exceptions or ()}
    elements = []
    for cle, el in trouves.items():
        if el['origine'] != 'dictionnaire':
            if cle in plis_exc:
                continue
            rx = _regex([el['texte']])
            if rx_exc and rx and not rx.search(hors_exceptions):
                continue
        rx = _regex([el['texte']])
        el['occurrences'] = len(rx.findall(texte)) if rx else 0
        if el['occurrences'] or el['origine'] == 'dictionnaire':
            elements.append(el)
    elements.sort(key=lambda x: (CATEGORIES.index(x['categorie']) if x['categorie'] in CATEGORIES else 99, plier(x['texte'])))
    return elements[:MAX_ELEMENTS]


def segments(texte, elements, limite=60000):
    """Texte de l'aperçu découpé en [texte, id de l'élément ou ''] pour le surlignage (la page n'insère que du texte)."""
    texte = str(texte or '')[:limite]
    par_pli = {plier(x['texte']): x['id'] for x in elements}
    rx = _regex([x['texte'] for x in elements])
    if not rx:
        return [[texte, '']]
    out, dernier = [], 0
    for m in rx.finditer(texte):
        if m.start() > dernier:
            out.append([texte[dernier:m.start()], ''])
        out.append([m.group(0), par_pli.get(plier(m.group(0)), '')])
        dernier = m.end()
    if dernier < len(texte):
        out.append([texte[dernier:], ''])
    return out


# ================================================================================================ remplacement (marqueur par forme exacte)
class Remplaceur:
    """Chaque forme rencontrée (texte exact, espaces compris) reçoit son marqueur ``[CATÉGORIE_n]`` (numéroté par catégorie, dans l'ordre
    d'apparition) : la remise des noms rend exactement l'original."""

    def __init__(self, elements):
        self.categorie = {plier(x['texte']): x['categorie'] for x in elements}
        self.rx = _regex([x['texte'] for x in elements])
        self.table, self.par_forme, self.compte = {}, {}, {}

    def marqueur(self, forme):
        if forme in self.par_forme:
            return self.par_forme[forme]
        cat = self.categorie.get(plier(forme), 'IDENTIFIANT')
        self.compte[cat] = self.compte.get(cat, 0) + 1
        m = '[%s_%d]' % (cat, self.compte[cat])
        while m in self.table:
            self.compte[cat] += 1
            m = '[%s_%d]' % (cat, self.compte[cat])
        self.table[m], self.par_forme[forme] = forme, m
        return m

    def zones(self, texte):
        return [(m.start(), m.end(), self.marqueur(m.group(0))) for m in self.rx.finditer(texte)] if self.rx else []

    def texte(self, texte):
        return _appliquer(texte, self.zones(texte))

    def categories(self):
        out = {}
        for m in self.table:
            cat = m[1:].rsplit('_', 1)[0]
            out[cat] = out.get(cat, 0) + 1
        return out


def _appliquer(texte, zones):
    out, dernier = [], 0
    for a, b, r in sorted(zones):
        if a < dernier:
            continue
        out.append(texte[dernier:a])
        out.append(r)
        dernier = b
    out.append(texte[dernier:])
    return ''.join(out)


STRICT = re.compile(r'\[(%s)_(\d{1,5})\]' % '|'.join(CATEGORIES))
_CAT_LIBRE = r'PERSONNE|SOCI[ÉE]T[ÉE]|ADRESSE|COURRIEL|T[ÉE]L[ÉE]PHONE|IBAN|NUM[ÉE]RO|DATE[ _\-]?(?:DE[ _\-]?)?NAISSANCE|R[ÉE]F[ÉE]RENCE|DOSSIER|IDENTIFIANT|LIEU|DATE|MONTANT'
LIBRE = re.compile(r'\[\s*(?:%s)\s*[ _\-]?\s*\d{1,6}\s*\]|(?<![\w\[])(?:%s)[ _\-]\d{1,6}(?![\w\]])' % (_CAT_LIBRE, _CAT_LIBRE), re.IGNORECASE)


class Restaurateur:
    """Marqueurs exacts de la table → valeurs ; un marqueur au bon format mais absent de la table est « inconnu », une forme approchante
    (casse, espace, accent, crochet manquant) est « modifiée » : les deux restent tels quels et sont signalés, jamais devinés."""

    def __init__(self, table):
        self.table = dict(table or {})
        self.remis, self.inconnus, self.modifies = 0, [], []

    def zones(self, texte):
        out, pris = [], []
        for m in STRICT.finditer(texte):
            pris.append((m.start(), m.end()))
            if m.group(0) in self.table:
                out.append((m.start(), m.end(), self.table[m.group(0)]))
                self.remis += 1
            elif m.group(0) not in self.inconnus:
                self.inconnus.append(m.group(0))
        for m in LIBRE.finditer(texte):
            if any(a <= m.start() < b for a, b in pris):
                continue
            if m.group(0) not in self.modifies:
                self.modifies.append(m.group(0)[:60])
        return out

    def texte(self, texte):
        return _appliquer(texte, self.zones(texte))


# ================================================================================================ XML des documents Office (sans réécrire le document)
_JETONS = re.compile(r'<[^>]*>|[^<]+')
_NOM = re.compile(r'<(/?)([\w:.\-]+)')
_ATTRIBUT = re.compile(r'(\s[\w:.\-]+=")([^"]*)(")')
_NUM = re.compile(r'&#(x[0-9a-fA-F]+|\d+);')
_ENTITES = {'&lt;': '<', '&gt;': '>', '&quot;': '"', '&apos;': "'", '&amp;': '&'}


def _desechapper(t):
    t = _NUM.sub(lambda m: chr(int(m.group(1)[1:], 16) if m.group(1)[0] == 'x' else int(m.group(1))), t)
    return re.sub(r'&(?:lt|gt|quot|apos|amp);', lambda m: _ENTITES[m.group(0)], t)


def _echapper(t, attribut=False):
    t = t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    return t.replace('"', '&quot;') if attribut else t


def _local(nom):
    return nom.rsplit(':', 1)[-1]


def traiter_xml(xml, transformer, frontieres=('p',), textes=('t', 'delText', 'instrText'), attributs=True):
    """Applique ``transformer`` (objet à ``zones(texte)``) au texte de chaque paragraphe (frontière), morceaux de texte réunis : un nom
    coupé en plusieurs morceaux (mise en forme différente) est retrouvé ; le remplacement est posé dans le premier morceau, les caractères
    suivants retirés des autres. Balises, attributs et mise en forme restent tels quels. Rend (xml, nombre de remplacements)."""
    jetons = _JETONS.findall(xml)
    pile, compteur, groupes, ouvrant = [], 0, {}, None
    for i, tok in enumerate(jetons):
        if tok.startswith('<'):
            if tok.startswith(('<?', '<!')):
                continue
            m = _NOM.match(tok)
            if not m:
                continue
            fermant, local = m.group(1) == '/', _local(m.group(2))
            auto = tok.endswith('/>')
            if local in frontieres and not auto:
                if fermant:
                    if pile:
                        pile.pop()
                else:
                    compteur += 1
                    pile.append(compteur)
            if local in textes and not fermant and not auto:
                ouvrant = (i, local)
            elif fermant:
                ouvrant = None
            continue
        if ouvrant is not None and ouvrant[0] == i - 1:
            groupes.setdefault(((pile[-1] if pile else 0), ouvrant[1]), []).append((ouvrant[0], i))
    total = 0
    for noeuds in groupes.values():
        morceaux = [_desechapper(jetons[t]) for _, t in noeuds]
        texte = ''.join(morceaux)
        zones = sorted(z for z in transformer.zones(texte))
        if not zones:
            continue
        total += len(zones)
        bornes, pos = [], 0
        for m in morceaux:
            bornes.append((pos, pos + len(m)))
            pos += len(m)
        nouveaux = [[] for _ in morceaux]
        for k, (a, b) in enumerate(bornes):
            c = a
            for za, zb, r in zones:
                if zb <= a or za >= b:
                    continue
                if za >= a:
                    nouveaux[k].append(texte[c:za])
                    nouveaux[k].append(r)
                c = max(c, min(zb, b))
            if c < b:
                nouveaux[k].append(texte[c:b])
        for (o, t), parts in zip(noeuds, nouveaux):
            neuf = ''.join(parts)
            jetons[t] = _echapper(neuf)
            if neuf != neuf.strip() and 'xml:space' not in jetons[o]:
                jetons[o] = jetons[o][:-1] + ' xml:space="preserve">'
    if attributs:
        for i, tok in enumerate(jetons):
            if tok.startswith('<') and not tok.startswith(('<?', '<!', '</')) and '="' in tok:
                def un(m):
                    nom = m.group(1).strip()[:-2]
                    if nom.startswith('xmlns') or _local(nom) == 'Ignorable' or _local(nom).startswith('rsid'):
                        return m.group(0)
                    valeur = _desechapper(m.group(2))
                    zones = transformer.zones(valeur)
                    if not zones:
                        return m.group(0)
                    return m.group(1) + _echapper(_appliquer(valeur, zones), True) + m.group(3)
                jetons[i] = _ATTRIBUT.sub(un, tok)
    return ''.join(jetons), total


def _texte_xml(xml, frontieres=('p',), textes=('t', 'delText', 'instrText')):
    """Texte des paragraphes (un par ligne), tel que ``traiter_xml`` le voit."""
    class Lecteur:
        def __init__(self):
            self.lignes = []

        def zones(self, texte):
            self.lignes.append(texte)
            return []
    lecteur = Lecteur()
    traiter_xml(xml, lecteur, frontieres, textes, attributs=False)
    return '\n'.join(lecteur.lignes)


def _feuilles_texte(xml):
    """Texte de toutes les feuilles d'un XML (balises retirées) : contrôle final, propriétés du document."""
    return '\n'.join(_desechapper(x) for x in re.findall(r'>([^<]+)<', xml) if x.strip())


_DOCX_PARTIES = re.compile(r'^(word/(document|header\d*|footer\d*|footnotes|endnotes|comments|commentsExtended|glossary/document)\.xml|'
                           r'word/charts/chart\d*\.xml|word/diagrams/data\d*\.xml)$')
_XLSX_PARTIES = re.compile(r'^(xl/sharedStrings\.xml|xl/worksheets/sheet\d+\.xml|xl/comments\d*\.xml|xl/threadedComments/.*\.xml|xl/workbook\.xml|'
                           r'xl/drawings/drawing\d*\.xml|xl/charts/chart\d*\.xml)$')
_PROPRIETES_EFFACEES = re.compile(r'(<(dc:creator|cp:lastModifiedBy|Company|Manager)>)[^<]*(</\2>)')


def _office_texte(raw, nature):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            noms = z.namelist()
            parties = _DOCX_PARTIES if nature == 'word' else _XLSX_PARTIES
            out = []
            for n in sorted(noms, key=lambda x: (not x.endswith(('document.xml', 'sharedStrings.xml')), x)):
                if parties.match(n):
                    xml = z.read(n).decode('utf-8', 'replace')
                    out.append(_texte_xml(xml, ('p',) if nature == 'word' else ('si', 'is', 'text', 'p', 'c')))
                elif n in ('docProps/core.xml', 'docProps/app.xml', 'docProps/custom.xml'):   # titre, sujet, mots-clés : relus aussi
                    out.append(_feuilles_texte(_PROPRIETES_EFFACEES.sub(r'\1\3', z.read(n).decode('utf-8', 'replace'))))
            return '\n'.join(x for x in out if x.strip())
    except (zipfile.BadZipFile, KeyError, RuntimeError, OSError):
        raise Stop('masquer56121_illisible') from None


def _office_transformer(raw, nature, transformer, nettoyer_proprietes=True):
    """Copie du Word ou de l'Excel : chaque partie XML traitée en place (mise en forme gardée). Rend (octets, remplacements, avertissements)."""
    avert = []
    try:
        zin = zipfile.ZipFile(io.BytesIO(raw))
    except (zipfile.BadZipFile, OSError):
        raise Stop('masquer56121_illisible') from None
    sortie = io.BytesIO()
    total = 0
    parties = _DOCX_PARTIES if nature == 'word' else _XLSX_PARTIES
    frontieres = ('p',) if nature == 'word' else ('si', 'is', 'text', 'p', 'c')
    images = 0
    with zin, zipfile.ZipFile(sortie, 'w', zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            donnees = zin.read(info.filename)
            nom = info.filename
            if re.search(r'/(media|embeddings)/', nom):
                images += 1
            elif nom.endswith(('.xml', '.rels')):
                xml = donnees.decode('utf-8', 'replace')
                if parties.match(nom):
                    xml, n = traiter_xml(xml, transformer, frontieres)
                    total += n
                elif nom.startswith(('docProps/', 'customXml/')) or nom.endswith('.rels') or nom in ('word/settings.xml', 'xl/workbook.xml'):
                    if nettoyer_proprietes and nom in ('docProps/core.xml', 'docProps/app.xml'):
                        xml = _PROPRIETES_EFFACEES.sub(r'\1\3', xml)
                    xml, n = traiter_xml(xml, transformer, frontieres=('__',), textes=('__',), attributs=True)
                    xml2 = re.sub(r'>([^<]+)<', lambda m: '>' + _echapper(transformer.texte(_desechapper(m.group(1)))) + '<', xml)
                    total += n + (xml2 != xml)
                    xml = xml2
                donnees = xml.encode('utf-8')
            zout.writestr(info, donnees)
    if images:
        avert.append('%d image(s) ou objet(s) incorporé(s) n’ont pas été examinés : relisez-les dans la copie.' % images)
    return sortie.getvalue(), total, avert


def _office_residus(octets, formes):
    """Contrôle final d'un Word ou d'un Excel : texte de TOUTES les parties XML (attributs compris) relu."""
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        tout = []
        for n in z.namelist():
            if n.endswith(('.xml', '.rels')):
                xml = z.read(n).decode('utf-8', 'replace')
                tout.append(_feuilles_texte(xml))
                tout.append(' '.join(_desechapper(v) for v in re.findall(r'="([^"]*)"', xml)))
                if n.startswith(('word/', 'xl/')) and (_DOCX_PARTIES.match(n) or _XLSX_PARTIES.match(n)):
                    tout.append(_texte_xml(xml, ('p', 'si', 'is', 'text', 'c')))
    return residus('\n'.join(tout), formes)


def residus(texte, formes):
    """Formes acceptées encore présentes (comparaison sans accent ni casse, mots entiers)."""
    pli = ' ' + re.sub(r'[^\w]+', ' ', plier(texte)) + ' '
    out = []
    for f in formes:
        cle = ' ' + re.sub(r'[^\w]+', ' ', plier(f)).strip() + ' '
        if cle.strip() and cle in pli:
            out.append(f)
    return out


# ================================================================================================ images (OCR local, rectangles)
def _mots_alignes(mots, formes):
    """Indices des mots OCR (ou du PDF) qui portent une forme : suite de mots consécutifs dont le texte compacté vaut la forme compactée."""
    cibles = {_compact(f) for f in formes if _compact(f)}
    if not cibles:
        return set()
    plus_long = max(len(x) for x in cibles)
    compacts = [_compact(m['texte']) for m in mots]
    retenus = set()
    for i in range(len(mots)):
        acc = ''
        for j in range(i, min(len(mots), i + 12)):
            acc += compacts[j]
            if not acc:
                continue
            if acc in cibles:
                retenus.update(range(i, j + 1))
                break
            if len(acc) > plus_long or not any(c.startswith(acc) for c in cibles):
                break
    # un mot qui CONTIENT une forme (collée à une ponctuation, courriel dans une phrase) est noirci en entier
    for i, c in enumerate(compacts):
        if i not in retenus and c and any(len(x) >= 4 and x in c for x in cibles):
            retenus.add(i)
    return retenus


def _ocr(png_octets):
    from . import vision56106 as V
    try:
        return V.mots_ocr(V._tesseract_tsv(png_octets))
    except Stop:
        raise Stop('masquer56121_ocr_absent') from None


def _pixels_image(raw, ext):
    from . import vision56106 as V
    if ext == '.png':
        try:
            return V.png_lire(raw)
        except Stop:
            raise Stop('masquer56121_illisible') from None
    try:
        w, h, _, _ = V.jpeg_info(raw)
    except Stop:
        raise Stop('masquer56121_illisible') from None
    piece = V.Piece(raw, 'image' + ext)
    try:
        return piece.rendu(max(w, h))
    except Stop as ex:
        raise Stop('masquer56121_outil_rendu' if str(ex) == 'outil_rendu_absent' else 'masquer56121_illisible') from None


def image_texte(raw, ext):
    from . import vision56106 as V
    w, h, c, px = _pixels_image(raw, ext)
    mots = _ocr(V.png(w, h, c, px))
    return V.texte_des_mots(mots), (w, h, c, px, mots)


def image_masquer(raw, ext, formes, prepare=None):
    """PNG : rectangles noirs sur les mots reconnus qui portent une forme acceptée. Rend (png, zones)."""
    from . import vision56106 as V
    w, h, c, px, mots = prepare[1] if prepare else image_texte(raw, ext)[1]
    indices = _mots_alignes(mots, formes)
    zones = V.rectangles(mots, indices, 1.0, w, h)
    return V.png(w, h, c, V.noircir(w, c, px, zones)), len(zones)


# ================================================================================================ PDF : caviardage réel
def _lecteur(raw):
    from ._vendor.pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(raw))
    except Exception:   # noqa: BLE001
        raise Stop('masquer56121_illisible') from None
    if r.is_encrypted:
        raise Stop('masquer56121_chiffre')
    return r


def pdf_texte(raw):
    r = _lecteur(raw)
    out = []
    for p in r.pages:
        try:
            out.append(p.extract_text() or '')
        except Exception:   # noqa: BLE001
            out.append('')
    texte = '\n'.join(out)
    if len(re.sub(r'\W', '', texte)) < 20 * max(1, len(r.pages)) // 2:   # scan : texte lu par l'OCR des images de page
        texte += '\n' + _pdf_texte_ocr(raw, r)
    return texte


def _pdf_texte_ocr(raw, lecteur):
    from . import vision56106 as V
    textes = []
    if V._outil('pdftoppm'):
        for n in range(1, len(lecteur.pages) + 1):
            try:
                w, h, c, px = V.pnm(V._rendu_outil(raw, n, 2200, True))
                textes.append(V.texte_des_mots(_ocr(V.png(w, h, c, px))))
            except Stop as ex:
                if str(ex) == 'masquer56121_ocr_absent':
                    raise
        return '\n'.join(textes)
    for page in lecteur.pages:
        for _nom, image in _images_page(page):
            dec = _decoder_image(image)
            if dec:
                textes.append(V.texte_des_mots(_ocr(V.png(*dec))))
    return '\n'.join(textes)


def _images_page(page):
    out = []
    try:
        res = page.get('/Resources')
        res = res.get_object() if res is not None else None
        xo = res.get('/XObject') if res is not None else None
        xo = xo.get_object() if xo is not None else None
        for nom in list(xo.keys()) if xo is not None else []:
            obj = xo[nom].get_object()
            if obj.get('/Subtype') == '/Image':
                out.append((nom, obj))
    except Exception:   # noqa: BLE001
        return out
    return out


def _decoder_image(obj):
    """(w, h, canaux, pixels) d'une image FlateDecode 8 bits en gris ou RVB ; None sinon (JPEG, masque, palette…)."""
    try:
        filtre = obj.get('/Filter')
        filtres = [str(x) for x in filtre] if isinstance(filtre, list) else [str(filtre)] if filtre is not None else []
        if filtres not in ([], ['/FlateDecode']) or int(obj.get('/BitsPerComponent', 8)) != 8 or obj.get('/DecodeParms') is not None:
            return None
        espace = str(obj.get('/ColorSpace'))
        canaux = {'/DeviceGray': 1, '/DeviceRGB': 3}.get(espace)
        if not canaux:
            return None
        w, h = int(obj['/Width']), int(obj['/Height'])
        px = bytearray(obj.get_data())
        if len(px) != w * h * canaux:
            return None
        return w, h, canaux, px
    except Exception:   # noqa: BLE001
        return None


def _pdf_images(pages):
    """PDF aplati : une image par page, à la taille de la page d'origine (points). ``pages`` : [(l_pt, h_pt, w, h, canaux, pixels)]."""
    objets, kids = [b'<< /Type /Catalog /Pages 2 0 R >>', None], []
    for l_pt, h_pt, w, h, c, px in pages:
        donnees = zlib.compress(bytes(px), 6)
        n_page = len(objets) + 1
        kids.append('%d 0 R' % n_page)
        contenu = ('q %.2f 0 0 %.2f 0 0 cm /Im0 Do Q' % (l_pt, h_pt)).encode()
        objets.append(('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /XObject << /Im0 %d 0 R >> >> /Contents %d 0 R >>'
                       % (l_pt, h_pt, n_page + 1, n_page + 2)).encode())
        objets.append(('<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n'
                       % (w, h, 'DeviceGray' if c == 1 else 'DeviceRGB', len(donnees))).encode() + donnees + b'\nendstream')
        objets.append(('<< /Length %d >>\nstream\n' % len(contenu)).encode() + contenu + b'\nendstream')
    objets[1] = ('<< /Type /Pages /Kids [%s] /Count %d >>' % (' '.join(kids), len(kids))).encode()
    out, positions = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n'), []
    for n, obj in enumerate(objets, 1):
        positions.append(len(out))
        out += b'%d 0 obj\n' % n + obj + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objets) + 1)
    for p in positions:
        out += b'%010d 00000 n \n' % p
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objets) + 1, xref)
    return bytes(out)


_BBOX_PAGE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', re.S)
_BBOX_MOT = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>')


def _pdf_par_rendu(raw, formes, nb_pages):
    """Avec Poppler : rendu de chaque page, mots du PDF (``pdftotext -bbox``) et de l'OCR noircis, PDF aplati (images seules)."""
    from . import vision56106 as V
    from .documents import _tool, command
    import tempfile
    with tempfile.TemporaryDirectory(prefix='axiorhub-masquer-') as td:
        source = Path(td) / 'source.pdf'
        source.write_bytes(raw)
        try:
            bbox = command([_tool('pdftotext'), '-bbox', '-enc', 'UTF-8', str(source), '-'], timeout=180)
        except Stop:
            bbox = ''
    tailles = [(float(a), float(b), c) for a, b, c in _BBOX_PAGE.findall(bbox)]
    ocr_ok = bool(V._outil('tesseract'))
    pages, zones_total = [], 0
    # Une liste partielle n'identifie plus sûrement le numéro de chaque page.
    # Sans les cadres de pdftotext, reprendre les dimensions du PDF, rotation incluse.
    original = _lecteur(raw) if len(tailles) != nb_pages else None
    for n in range(1, nb_pages + 1):
        if original is None:
            l_pt, h_pt, corps = tailles[n - 1]
            cote = int(max(l_pt, h_pt) * 150 / 72)
        else:
            page = original.pages[n - 1]
            l_pt, h_pt = float(page.mediabox.width), float(page.mediabox.height)
            if int(page.get('/Rotate', 0) or 0) % 180 == 90:
                l_pt, h_pt = h_pt, l_pt
            if not (0 < l_pt <= 14400 and 0 < h_pt <= 14400):
                raise Stop('masquer56121_illisible')
            corps = ''
            cote = max(1, min(4096, int(max(l_pt, h_pt) * 150 / 72)))
        try:
            w, h, c, px = V.pnm(V._rendu_outil(raw, n, cote, False))
        except Stop:
            raise Stop('masquer56121_outil_rendu') from None
        k = w / l_pt
        mots = [{'texte': _desechapper(t), 'x': int(float(x0) * k), 'y': int(float(y0) * k), 'w': int((float(x1) - float(x0)) * k) + 1,
                 'h': int((float(y1) - float(y0)) * k) + 1, 'conf': 99, 'ligne': ('pdf', round(float(y0) / 3))} for x0, y0, x1, y1, t in _BBOX_MOT.findall(corps)]
        zones = V.rectangles(mots, _mots_alignes(mots, formes), 1.0, w, h)
        if ocr_ok:
            ocr = _ocr(V.png(w, h, c, px))
            zones += V.rectangles(ocr, _mots_alignes(ocr, formes), 1.0, w, h)
        elif len(re.sub(r'\W', '', ' '.join(m['texte'] for m in mots))) < 20:
            raise Stop('masquer56121_ocr_absent')
        zones_total += len(zones)
        pages.append((l_pt, h_pt, w, h, c, V.noircir(w, c, px, zones)))
    return _pdf_images(pages), zones_total, []


_SHOW = (b'Tj', b'TJ', b"'", b'"')


def _pdf_sans_rendu(raw, formes):
    """Sans Poppler : affichages de texte portant une forme RETIRÉS du contenu (rectangle noir à leur place), images FlateDecode des scans
    noircies sur le texte reconnu par l'OCR, annotations, formulaires, signets, noms et métadonnées retirés. Rend (octets, zones, avert.)."""
    from ._vendor.pypdf import PdfWriter
    from ._vendor.pypdf.generic import ContentStream, NameObject, FloatObject, StreamObject, NumberObject
    from . import vision56106 as V
    lecteur = _lecteur(raw)
    ecrivain = PdfWriter()
    cibles = [_compact(f) for f in formes if _compact(f)]
    zones_total, avert = 0, []
    for page_l in lecteur.pages:
        for cle in ('/Annots', '/AA'):   # retirés AVANT la copie : aucun objet d'annotation n'est recopié
            if cle in page_l:
                del page_l[cle]
        page = ecrivain.add_page(page_l)
        # ------------------------------------------------------------ images (scans)
        for nom, obj in _images_page(page):
            try:
                l_img, h_img = int(obj['/Width']), int(obj['/Height'])
            except (KeyError, TypeError, ValueError):
                continue
            dec = _decoder_image(obj)
            grande = l_img * h_img >= 250_000
            if dec is None:
                if grande:
                    raise Stop('masquer56121_pdf_image')
                avert.append('Une petite image (logo, tampon) n’a pas été examinée : relisez-la.')
                continue
            w, h, c, px = dec
            if w * h < 40_000:
                avert.append('Une petite image (logo, tampon) n’a pas été examinée : relisez-la.')
                continue
            mots = _ocr(V.png(w, h, c, px))
            zones = V.rectangles(mots, _mots_alignes(mots, formes), 1.0, w, h)
            if zones:
                neuf = StreamObject()
                neuf._data = zlib.compress(bytes(V.noircir(w, c, px, zones)), 6)
                neuf.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
                             NameObject('/Width'): NumberObject(w), NameObject('/Height'): NumberObject(h),
                             NameObject('/ColorSpace'): NameObject('/DeviceGray' if c == 1 else '/DeviceRGB'),
                             NameObject('/BitsPerComponent'): NumberObject(8), NameObject('/Filter'): NameObject('/FlateDecode')})
                xo = page['/Resources'].get_object()['/XObject'].get_object()
                xo[NameObject(nom)] = ecrivain._add_object(neuf)
                zones_total += len(zones)
        # ------------------------------------------------------------ texte
        contenu = page.get_contents()
        if contenu is None or not cibles:
            continue
        ops = ContentStream(contenu, ecrivain, 'bytes').operations
        montres = [i for i, (_, op) in enumerate(ops) if op in _SHOW]
        if not montres:
            continue

        def texte_de(garder):
            essai = ContentStream(None, ecrivain, 'bytes')
            essai.operations = [o for i, o in enumerate(ops) if o[1] not in _SHOW or i in garder]
            page.replace_contents(essai)
            try:
                return page.extract_text() or ''
            except Exception:   # noqa: BLE001
                return ''
        if not any(x in _compact(texte_de(set(montres))) for x in cibles):
            page.replace_contents(ContentStream(contenu, ecrivain, 'bytes'))
            continue
        textes = {i: _compact(texte_de({i})) for i in montres}
        # texte compacté de la page, chaque caractère rattaché à son affichage : une forme coupée en plusieurs affichages (un par lettre,
        # un par mot) est retrouvée ; les formes les plus longues d'abord (un courriel avant le nom qu'il contient)
        concat, proprietaires = [], []
        for j in montres:
            concat.append(textes[j])
            proprietaires.extend([j] * len(textes[j]))
        concat = ''.join(concat)
        retirer = set()
        for x in sorted(set(cibles), key=len, reverse=True):
            debut = concat.find(x)
            while debut >= 0:
                retirer.update(proprietaires[debut:debut + len(x)])
                debut = concat.find(x, debut + 1)
        geometrie = _geometrie(page, ops)
        nouvelles = [o for i, o in enumerate(ops) if i not in retirer]
        rects = []
        for i in sorted(retirer):
            x, y, taille, n = geometrie.get(i, (0, 0, 12, 10))
            largeur = max(taille, n * taille * 0.6)
            rects.append((x - 1, y - 0.3 * taille, largeur + 2, taille * 1.25))
        flux = ContentStream(None, ecrivain, 'bytes')
        flux.operations = [([], b'q')] + nouvelles + [([], b'Q'), ([], b'q'), ([NumberObject(0)], b'g')]
        for x, y, l, h in rects:
            flux.operations.append(([FloatObject(round(x, 2)), FloatObject(round(y, 2)), FloatObject(round(l, 2)), FloatObject(round(h, 2))], b're'))
        flux.operations += [([], b'f'), ([], b'Q')] if rects else [([], b'Q')]
        page.replace_contents(flux)
        zones_total += len(rects)
    for cle in ('/AcroForm', '/Outlines', '/Names', '/Metadata', '/OpenAction', '/AA'):
        if cle in ecrivain._root_object:
            del ecrivain._root_object[cle]
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue(), zones_total, sorted(set(avert))


def _geometrie(page, ops):
    """Origine (x, y), taille effective de la police et nombre de caractères de chaque affichage de texte (même suivi d'état que
    ``pdfmasque5677``)."""
    from . import pdfmasque5677 as PM
    out = {}
    ctm, pile, taille, interligne = [1, 0, 0, 1, 0, 0], [], 12.0, 0.0
    tm = tlm = [1, 0, 0, 1, 0, 0]
    for i, (operandes, op) in enumerate(ops):
        if op == b'q':
            pile.append((list(ctm), taille, interligne))
        elif op == b'Q' and pile:
            ctm, taille, interligne = pile.pop()
        elif op == b'cm':
            n = PM._nums(operandes)
            if n and len(n) == 6:
                ctm = PM._mult(n, ctm)
        elif op == b'Tf':
            n = PM._nums(operandes[1:2])
            taille = n[0] if n else taille
        elif op == b'TL':
            n = PM._nums(operandes)
            interligne = n[0] if n else interligne
        elif op == b'BT':
            tm = tlm = [1, 0, 0, 1, 0, 0]
        elif op in (b'Td', b'TD'):
            n = PM._nums(operandes)
            if n and len(n) == 2:
                if op == b'TD':
                    interligne = -n[1]
                tm = tlm = PM._mult([1, 0, 0, 1, n[0], n[1]], tlm)
        elif op == b'Tm':
            n = PM._nums(operandes)
            if n and len(n) == 6:
                tm = tlm = n
        elif op == b'T*':
            tm = tlm = PM._mult([1, 0, 0, 1, 0, -interligne], tlm)
        if op in (b"'", b'"'):
            tm = tlm = PM._mult([1, 0, 0, 1, 0, -interligne], tlm)
        if op in _SHOW:
            plein = PM._mult(tm, ctm)
            effective = abs(taille) * math.hypot(plein[2], plein[3]) or 12.0
            n = 0
            for x in operandes:
                if isinstance(x, (bytes, str)):
                    n += len(x)
                elif isinstance(x, list):
                    n += sum(len(y) for y in x if isinstance(y, (bytes, str)))
                else:
                    try:
                        n += sum(len(y) for y in x if isinstance(y, (bytes, str)))
                    except TypeError:
                        n += len(str(x))
            out[i] = (plein[4], plein[5], effective, max(1, n))
    return out


def pdf_masquer(raw, formes):
    """Copie caviardée : par rendu (Poppler présent) ou par retrait des affichages de texte ; contrôle final par extraction."""
    from . import vision56106 as V
    lecteur = _lecteur(raw)
    nb = len(lecteur.pages)
    if V._outil('pdftoppm'):
        octets, zones, avert = _pdf_par_rendu(raw, formes, nb)
    else:
        octets, zones, avert = _pdf_sans_rendu(raw, formes)
    restes = residus(pdf_texte_brut(octets), formes)
    if restes:
        raise Stop('masquer56121_residu')
    return octets, zones, avert


def pdf_texte_brut(octets):
    try:
        r = _lecteur(octets)
        return '\n'.join((p.extract_text() or '') for p in r.pages)
    except Stop:
        return ''


# ================================================================================================ pièce : lecture et copie masquée
def _format(nom):
    ext = PurePosixPath(str(nom or '')).suffix.lower()
    if ext not in FORMATS:
        raise Stop('masquer56121_format')
    return ext, FORMATS[ext]


def _octets(d):
    brut = d.get('fichier')
    if not brut:
        return None
    try:
        raw = base64.b64decode(str(brut), validate=True)
    except (binascii.Error, ValueError):
        raise Stop('masquer56121_requete') from None
    if len(raw) > MAX_OCTETS:
        raise Stop('masquer56121_trop_gros')
    return raw


def lire_piece(nom, raw):
    """(format, texte, préparation éventuelle) d'une pièce."""
    ext, nature = _format(nom)
    from .pieces56121 import chiffre
    if chiffre(nom, raw):
        raise Stop('masquer56121_chiffre')
    if nature in ('word', 'excel'):
        return nature, _office_texte(raw, nature), None
    if nature == 'pdf':
        return nature, pdf_texte(raw), None
    if nature == 'image':
        texte, prep = image_texte(raw, ext)
        return nature, texte, (texte, prep)
    try:
        return nature, raw.decode('utf-8-sig'), None
    except UnicodeDecodeError:
        return nature, raw.decode('cp1252', 'replace'), None


def copie(nom, raw, nature, elements, prepare=None):
    """(octets de la copie, nom de la copie, table {marqueur: valeur}, catégories, zones, avertissements)."""
    rem = Remplaceur(elements)
    formes = [x['texte'] for x in elements]
    base = PurePosixPath(str(nom)).stem or 'piece'
    avert = []
    zones = 0
    if nature in ('word', 'excel'):
        octets, zones, avert = _office_transformer(raw, nature, rem)
        if _office_residus(octets, formes):
            raise Stop('masquer56121_residu')
        nom_copie = '%s (copie masquée)%s' % (base, '.docx' if nature == 'word' else '.xlsx')
    elif nature == 'pdf':
        octets, zones, avert = pdf_masquer(raw, formes)
        for f in formes:
            rem.marqueur(f)
        nom_copie = '%s (copie caviardée).pdf' % base
    elif nature == 'image':
        octets, zones = image_masquer(raw, PurePosixPath(str(nom)).suffix.lower(), formes, prepare)
        for f in formes:
            rem.marqueur(f)
        nom_copie = '%s (copie masquée).png' % base
    else:
        texte = raw.decode('utf-8-sig', 'replace') if isinstance(raw, (bytes, bytearray)) else str(raw)
        sortie = rem.texte(texte)
        zones = len(rem.table)
        if residus(sortie, formes):
            raise Stop('masquer56121_residu')
        octets = sortie.encode('utf-8')
        nom_copie = '%s (copie masquée).txt' % base
    return octets, nom_copie, dict(rem.table), rem.categories(), zones, avert


def remettre_word(raw, table):
    """Word renvoyé par un outil extérieur → vrais noms (mise en forme gardée). Rend (octets, bilan)."""
    rest = Restaurateur(table)
    octets, _, _ = _office_transformer(raw, 'word', rest, nettoyer_proprietes=False)
    return octets, {'remis': rest.remis, 'inconnus': rest.inconnus[:50], 'modifies': rest.modifies[:50]}


# ================================================================================================ listes du cabinet (dictionnaire, exceptions)
def _lignes(valeur):
    out = []
    for x in str(valeur or '').splitlines():
        x = re.sub(r'\s+', ' ', x).strip()
        if not x:
            continue
        if not 2 <= len(x) <= 200:
            raise Stop('masquer56121_listes')
        out.append(x)
    if len(out) > MAX_LISTE:
        raise Stop('masquer56121_listes')
    return list(dict.fromkeys(out))


def listes(desk):
    v = desk.settings(CLE_LISTES, {}) or {}
    return {'dictionnaire': [x for x in v.get('dictionnaire', []) if isinstance(x, dict)], 'exceptions': [str(x) for x in v.get('exceptions', [])],
            'version': int(v.get('version') or 0)}


def enregistrer_listes(desk, qui, d):
    """Dictionnaire (« texte ; catégorie » par ligne, catégorie facultative) et exceptions (une par ligne). Avocats et administrateur."""
    if qui[1] not in ('administrateur', 'avocat'):
        raise Stop('masquer56121_role')
    dico = []
    for ligne in _lignes(d.get('dictionnaire')):
        texte, _, cat = ligne.partition(';')
        cat = cat.strip().upper() or 'PERSONNE'
        cat = {'SOCIÉTÉ': 'SOCIETE', 'TÉLÉPHONE': 'TELEPHONE', 'NUMÉRO': 'NUMERO', 'RÉFÉRENCE': 'REFERENCE'}.get(cat, cat)
        if cat not in CATEGORIES or not 2 <= len(texte.strip()) <= 200:
            raise Stop('masquer56121_listes')
        dico.append({'texte': texte.strip(), 'categorie': cat})
    exceptions = _lignes(d.get('exceptions'))
    avant = listes(desk)
    valeur = {'dictionnaire': dico, 'exceptions': exceptions, 'version': avant['version'] + 1}
    desk.setting(CLE_LISTES, valeur)
    desk.audit('masquer56121_listes', {'par': qui[0], 'dictionnaire': len(dico), 'exceptions': len(exceptions), 'version': valeur['version']})
    return {'ok': True, 'version': valeur['version'], 'dictionnaire': len(dico), 'exceptions': len(exceptions),
            'message': 'Listes du cabinet enregistrées.'}


# ================================================================================================ tables de correspondance (chiffrées)
def _cle(desk):
    from . import vault567
    dossier = Path(desk.c['state_dir']) / 'vault' / 'masquer56121'
    fichier = dossier / '.master.key'
    try:
        dossier.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not fichier.exists():
            vault567._nouvelle_cle(fichier)
        return vault567._fernet(vault567.contenu_cle(fichier))
    except (ImportError, OSError):
        raise Stop('masquer56121_cle') from None
    except Stop:
        raise Stop('masquer56121_cle') from None


def _matter(desk, qui, matter):
    matter = str(matter or '').strip()
    if not matter:
        return None
    from .common import load_matters
    from .membres5650 import viewer_hidden
    if matter in (viewer_hidden() or frozenset()):
        raise Stop('masquer56121_dossier')
    m = next((x for x in load_matters(desk.c) if str(x['id']) == matter), None)
    if m is None:
        raise Stop('masquer56121_dossier')
    return m


def ranger_table(desk, qui, matter, piece, nature, table, categories):
    ensure_schema(desk)
    f = _cle(desk)
    ident = secrets.token_hex(16)
    chiffre_ = f.encrypt(json.dumps({'table': table, 'piece': piece}, ensure_ascii=False).encode('utf-8')).decode('ascii')
    desk.db.execute('INSERT INTO masquer56121_tables(id,cree,compte,matter,piece,format,elements,categories,chiffre) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident, _maintenant(), str(qui[0])[:120], str(matter or ''), str(piece)[:160], nature, len(table), json.dumps(categories, sort_keys=True),
                     chiffre_))
    desk.db.commit()
    return ident


def _ligne_table(desk, qui, ident):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM masquer56121_tables WHERE id=?', (str(ident or ''),)).fetchone()
    if not r:
        raise Stop('masquer56121_table')
    r = dict(r)
    if r['matter']:
        try:
            _matter(desk, qui, r['matter'])
        except Stop:
            raise Stop('masquer56121_table') from None
    elif r['compte'] != qui[0] and qui[1] != 'administrateur':
        raise Stop('masquer56121_table')
    return r


def lire_table(desk, qui, ident):
    r = _ligne_table(desk, qui, ident)
    try:
        contenu = json.loads(_cle(desk).decrypt(r['chiffre'].encode('ascii')).decode('utf-8'))
    except Stop:
        raise
    except Exception:   # noqa: BLE001
        raise Stop('masquer56121_cle') from None
    return r, contenu.get('table') or {}


def tables(desk, qui, matter=''):
    """Tables visibles : celles des dossiers ouverts à la personne ; « sans dossier » : les siennes (toutes pour l'administrateur)."""
    ensure_schema(desk)
    from .membres5650 import viewer_hidden
    caches = viewer_hidden() or frozenset()
    sql, params = 'SELECT id, cree, compte, matter, piece, format, elements, categories FROM masquer56121_tables', []
    if matter:
        sql += ' WHERE matter=?'
        params.append(str(matter))
    out = []
    from .common import load_matters, matter_display
    noms = {str(m['id']): matter_display(m) for m in load_matters(desk.c)}
    for r in desk.db.execute(sql + ' ORDER BY cree DESC LIMIT 200', params):
        r = dict(r)
        if r['matter'] and (r['matter'] in caches or r['matter'] not in noms):
            continue
        if not r['matter'] and r['compte'] != qui[0] and qui[1] != 'administrateur':
            continue
        r['categories'] = json.loads(r['categories'] or '{}')
        r['dossier'] = noms.get(r['matter'], 'Sans dossier')
        out.append(r)
    return {'tables': out}


def exporter_table(desk, qui, ident):
    r, table = lire_table(desk, qui, ident)
    desk.audit('masquer56121_table_export', {'par': qui[0], 'table': r['id'], 'matter': r['matter'], 'elements': len(table)})
    lignes = ['marqueur;valeur'] + ['%s;%s' % (k, str(v).replace(';', ',').replace('\n', ' ')) for k, v in sorted(table.items())]
    return '\n'.join(lignes) + '\n', 'table-de-correspondance-%s.csv' % r['id'][:8]


# ================================================================================================ actions
def _elements_valides(liste_):
    if not isinstance(liste_, list):
        raise Stop('masquer56121_requete')
    if len(liste_) > MAX_ELEMENTS:
        raise Stop('masquer56121_trop_elements')
    out, vus = [], set()
    for x in liste_:
        if not isinstance(x, dict):
            raise Stop('masquer56121_element')
        texte = re.sub(r'\s+', ' ', str(x.get('texte') or '')).strip()
        cat = str(x.get('categorie') or '')
        if not 2 <= len(texte) <= 200 or cat not in CATEGORIES:
            raise Stop('masquer56121_element')
        if plier(texte) in vus:
            continue
        vus.add(plier(texte))
        out.append({'id': _ident(texte), 'texte': texte, 'categorie': cat})
    return out


def _entree(d):
    """(nom, octets, nature, texte, préparation) de la demande : fichier déposé ou texte collé."""
    raw = _octets(d)
    if raw is None:
        texte = str(d.get('texte') or '')
        if not texte.strip():
            raise Stop('masquer56121_vide')
        if len(texte) > MAX_TEXTE:
            raise Stop('masquer56121_trop_gros')
        return 'texte-colle.txt', texte.encode('utf-8'), 'texte', texte, None
    nom = PurePosixPath(str(d.get('nom') or 'piece')).name[:160]
    nature, texte, prep = lire_piece(nom, raw)
    return nom, raw, nature, texte, prep


def detecteur_local(desk):
    """Point d'extension (§ 9.10) : détecteur local supplémentaire. Aucun adaptateur n'est livré : rend None (désactivé)."""
    reglage = (desk.settings('masquer56121:detecteurs', {}) or {}) if desk is not None else {}
    if not isinstance(reglage, dict) or not (reglage.get('gliner2') or {}).get('actif'):
        return None
    return None     # même activé, rien n'est employé tant que le modèle n'a pas été évalué, téléchargé avec accord et contrôlé


def etat_detecteurs(desk):
    import importlib.util
    out = []
    for ident, d in DETECTEURS.items():
        try:
            present = importlib.util.find_spec(d['module']) is not None
        except (ImportError, ValueError):
            present = False
        modele = Path(desk.c['state_dir']) / 'modeles' / ident / 'model.onnx'
        out.append({'id': ident, 'libelle': d['libelle'], 'taille': d['taille'], 'licence': d['licence'], 'actif': False,
                    'installe': bool(present and modele.is_file()),
                    'message': 'Désactivé. Le modèle (%s) ne sera téléchargé qu’avec votre accord, après son évaluation sur des pièces fictives '
                               '(rappel, précision, temps par page) ; il ne servira jamais seul, seulement de second filet.' % d['taille']})
    return out


def analyser(desk, qui, d):
    nom, raw, nature, texte, prep = _entree(d)
    if not texte.strip():
        raise Stop('masquer56121_sans_texte')
    l = listes(desk)
    supp = [x for x in (d.get('categories') or []) if x in SUPPLEMENTAIRES] if isinstance(d.get('categories'), list) else []
    elements = detecter(_config(desk), texte, [(x['texte'], x['categorie']) for x in l['dictionnaire']], l['exceptions'], supp, detecteur_local(desk))
    pays = str(d.get('pays') or 'FR+CA')
    return {'nom': nom, 'format': nature, 'elements': elements, 'segments': segments(texte, elements), 'caracteres': len(texte),
            'pays': pays if pays in PAYS else 'FR+CA', 'avertissement': AVERTISSEMENT,
            'libelles': {k: LIBELLES[k] for k in CATEGORIES}}


def produire(desk, qui, d):
    nom, raw, nature, texte, prep = _entree(d)
    elements = _elements_valides(d.get('elements') or [])
    m = _matter(desk, qui, d.get('dossier'))
    l = listes(desk)
    for x in l['dictionnaire']:   # dictionnaire du cabinet : toujours masqué, même décoché
        if plier(x['texte']) not in {plier(y['texte']) for y in elements} and _regex([x['texte']]).search(texte):
            elements.append({'id': _ident(x['texte']), 'texte': x['texte'], 'categorie': x['categorie']})
    _cle(desk)    # coffre disponible AVANT de produire : sans table rangée, aucune copie
    octets, nom_copie, table, categories, zones, avert = copie(nom, raw, nature, elements, prep)
    ident = ranger_table(desk, qui, m['id'] if m else '', nom, nature, table, categories) if table else ''
    from .releve56121 import inscrire_local
    piece = {'nom': nom, 'format': nature, 'empreinte': hashlib.sha256(raw).hexdigest(), 'octets': len(raw), 'traitement': 'copie_masquee',
             'etat': 'locale', 'motif': '', 'zones': zones, 'copie_sha256': hashlib.sha256(octets).hexdigest()}
    inscrire_local(desk, 'masquage_local', qui[0], m['id'] if m else '', [piece], categories)
    desk.audit('masquer56121_copie', {'par': qui[0], 'matter': m['id'] if m else '', 'piece': nom, 'format': nature, 'elements': len(table),
                                      'categories': categories, 'table': ident})
    return {'ok': True, 'nom': nom_copie, 'type': TYPES[nature], 'fichier': base64.b64encode(octets).decode('ascii'), 'table': ident,
            'elements': len(table), 'categories': categories, 'zones': zones, 'avertissements': avert, 'avertissement': AVERTISSEMENT,
            'message': 'Copie masquée prête (%d élément%s). La pièce d’origine n’est pas modifiée.' % (len(table), 's' if len(table) > 1 else '')}


def remettre(desk, qui, d):
    raw = _octets(d)
    if raw is None or PurePosixPath(str(d.get('nom') or '')).suffix.lower() != '.docx':
        raise Stop('masquer56121_word')
    r, table = lire_table(desk, qui, d.get('table'))
    try:
        octets, bilan = remettre_word(raw, table)
    except Stop:
        raise
    except Exception:   # noqa: BLE001
        raise Stop('masquer56121_illisible') from None
    nom = PurePosixPath(str(d.get('nom'))).stem
    from .releve56121 import inscrire_local
    inscrire_local(desk, 'noms_remis', qui[0], r['matter'], [{'nom': PurePosixPath(str(d.get('nom'))).name[:160], 'format': 'word',
                                                              'empreinte': hashlib.sha256(raw).hexdigest(), 'octets': len(raw), 'traitement': 'noms_remis',
                                                              'etat': 'locale', 'motif': ''}], {})
    desk.audit('masquer56121_remise', {'par': qui[0], 'table': r['id'], 'matter': r['matter'], 'remis': bilan['remis'],
                                       'inconnus': len(bilan['inconnus']), 'modifies': len(bilan['modifies'])})
    alerte = ''
    if bilan['inconnus'] or bilan['modifies']:
        alerte = ('Certains marqueurs n’ont pas été remis : %d inconnu(s) de la table, %d modifié(s) par l’outil extérieur. Ils restent tels quels '
                  'dans le document ; rien n’a été deviné.' % (len(bilan['inconnus']), len(bilan['modifies'])))
    return {'ok': True, 'nom': '%s (noms remis).docx' % nom, 'type': TYPES['word'], 'fichier': base64.b64encode(octets).decode('ascii'),
            'remis': bilan['remis'], 'inconnus': bilan['inconnus'], 'modifies': bilan['modifies'], 'alerte': alerte,
            'message': '%d marqueur%s remplacé%s par les vrais noms.' % (bilan['remis'], 's' if bilan['remis'] > 1 else '', 's' if bilan['remis'] > 1 else '')}


def etat(desk, qui):
    from .common import load_matters, matter_display
    from .membres5650 import viewer_hidden
    from . import vision56106 as V
    caches = viewer_hidden() or frozenset()
    l = listes(desk)
    return {'outils': V.outils(), 'listes': {'dictionnaire': '\n'.join('%s ; %s' % (x['texte'], x['categorie']) for x in l['dictionnaire']),
                                             'exceptions': '\n'.join(l['exceptions']), 'version': l['version']},
            'peut_regler_listes': qui[1] in ('administrateur', 'avocat'),
            'dossiers': [{'id': str(m['id']), 'nom': matter_display(m)} for m in load_matters(desk.c) if str(m['id']) not in caches][:500],
            'pays': [{'id': k, 'nom': v[0], 'identifiants': v[1]} for k, v in PAYS.items()],
            'categories': [{'id': k, 'nom': LIBELLES[k]} for k in CATEGORIES], 'supplementaires': [{'id': k, 'nom': LIBELLES[k]} for k in SUPPLEMENTAIRES],
            'detecteurs': etat_detecteurs(desk), 'avertissement': AVERTISSEMENT, 'local': LOCAL}


# ================================================================================================ page et routes
def page_html(desk, auth, prefix, env, args):
    return ('<section class="mp121" data-mp121 aria-labelledby="mp121-titre"><h1 id="mp121-titre">Masquer une pièce</h1>'
            '<p class="mp121-local" role="note">%s</p>'
            '<div class="mp121-onglets" role="tablist"><button type="button" role="tab" class="ax-btn" data-mp121-onglet="masquer" aria-selected="true">'
            'Masquer une pièce</button><button type="button" role="tab" class="ax-btn ghost" data-mp121-onglet="remettre" aria-selected="false">'
            'Remettre les noms dans un Word</button></div>'
            '<div data-mp121-zone="masquer"></div><div data-mp121-zone="remettre" hidden></div>'
            '<p class="mp121-statut" role="status" aria-live="polite" data-mp121-statut></p></section>'
            '<script defer src="%s"></script>') % (e(LOCAL), e(prefix + '/static/v56121-masquer.js', quote=True))


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    return method == 'POST' and reste in ECRITURES


def _out(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _corps(env, auth):
    import hmac
    if env.get('HTTP_ORIGIN') != auth['origin'] or not hmac.compare_digest(env.get('HTTP_X_CSRF_TOKEN', ''), auth['csrf']):
        raise Stop('origine_ou_csrf_refuse')
    try:
        longueur = int(env.get('CONTENT_LENGTH', '0') or 0)
    except ValueError:
        raise Stop('masquer56121_requete') from None
    if longueur > MAX_CORPS or longueur < 0:
        raise Stop('masquer56121_trop_gros')
    if env.get('CONTENT_TYPE', '').split(';')[0] != 'application/json':
        raise Stop('masquer56121_requete')
    try:
        data = json.loads(env['wsgi.input'].read(longueur).decode('utf-8') or '{}')
    except (ValueError, UnicodeError):
        raise Stop('masquer56121_requete') from None
    if not isinstance(data, dict):
        raise Stop('masquer56121_requete')
    return data


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    qui = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(qui[1], method, name):
            raise Stop('masquer56121_role' if method == 'POST' and reste in ECRITURES else 'masquer56121_table')
        if method in ('GET', 'HEAD'):
            if reste == 'etat':
                return _out(etat(desk, qui))
            if reste == 'tables':
                return _out(tables(desk, qui, str(args.get('dossier') or '')))
            texte, nom = exporter_table(desk, qui, args.get('id'))
            return {'status': '200 OK', 'kind': 'text/csv; charset=utf-8', 'body': '﻿' + texte,
                    'headers': [('Content-Disposition', 'attachment; filename="%s"' % nom), ('Cache-Control', 'private, no-store')]}
        d = _corps(env, auth)
        if reste == 'analyser':
            return _out(analyser(desk, qui, d))
        if reste == 'produire':
            return _out(produire(desk, qui, d))
        if reste == 'remettre':
            return _out(remettre(desk, qui, d))
        return _out(enregistrer_listes(desk, qui, d))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in MESSAGES:
            return _out({'error': code, 'message': MESSAGES[code]}, STATUTS.get(code, '422 Unprocessable Entity'))
        from .erreurs5634 import explain
        return _out({'error': code, 'message': explain(code)}, '422 Unprocessable Entity')

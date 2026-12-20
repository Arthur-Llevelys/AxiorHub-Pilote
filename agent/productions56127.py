"""5.6.127 (lots AP et NA, constats de l'avocat du 19 décembre 2026) : AxiorHub ne relit jamais ses propres productions comme des pièces
reçues, et lit la nature d'un document dans son contenu avant son nom.

Constat : l'analyse d'un avis de procédure dépose une note interne Word dans le dossier (``notes5666.deposit``) ; le scan suivant voyait
ce fichier, le prenait pour un « avis de renvoi » d'après son nom (``notices440.looks_like_notice``), l'analysait et déposait une
nouvelle note « (2) », « (3) »… ; chaque note passait aussi par l'analyse des « nouvelles écritures reçues » (``delta56100``) :
des dizaines de notes inutiles dans « À relire ».

- **Registre des productions** (``productions56127``) : chaque fichier déposé par AxiorHub dans un dossier y est inscrit (empreinte du
  contenu, chemin, dossier, nature). Un fichier inscrit n'est jamais analysé comme un avis ni comme des écritures, même renommé
  (empreinte) ou déplacé.
- **Signatures de contenu** : phrases qu'AxiorHub écrit dans ses notes et qu'aucune pièce reçue ne contient ; elles reconnaissent aussi
  les notes déposées avant ce registre (versions 5.6.66 à 5.6.126).
- **Nature d'un document lue dans son contenu** (``nature``) : écriture d'une partie (conclusions, assignation, requête, mémoire, note
  en délibéré), bordereau de pièces, décision ou ordonnance, avis ou convocation du greffe. Le nom du fichier ne sert qu'à départager.

Rien n'est supprimé ni modifié dans les dossiers : ce module ne fait que reconnaître.
"""
import hashlib
from pathlib import PurePosixPath
import re
import unicodedata

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('dossiers', 'productions_axiorhub', 'productions56127', 'desk.sqlite3', 'matter'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS productions56127(sha256 TEXT PRIMARY KEY, chemin TEXT NOT NULL DEFAULT '', matter TEXT NOT NULL DEFAULT '',
  nature TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS productions56127_chemin ON productions56127(chemin);'''

# Phrases écrites par AxiorHub dans ses notes internes (notices440.compose, delta56100.note_texte, notes5666) : aucune pièce reçue ne les
# contient. Comparées sans accents ni majuscules, apostrophes et tirets normalisés.
SIGNATURES = (
    'aucun destinataire n\'est parametre pour ce dossier',
    'pour qu\'axiorhub prepare directement le courriel d\'information',
    'note interne - nouvelles ecritures recues',
    'rien n\'a ete applique au dossier',
    'cree automatiquement par axiorhub',
    'certaines dates sont a verifier sur l\'original',
)
# Nom d'une note interne déposée par AxiorHub sans règle de nommage du cabinet : « AAAA-MM-JJ - Note interne - … ».
NOM_NOTE = re.compile(r'^\d{4}-\d{2}-\d{2} - note interne - ')

NATURES = {'ecriture': 'Écritures d’une partie', 'bordereau': 'Bordereau de pièces', 'decision': 'Décision ou ordonnance',
           'avis': 'Avis ou convocation du greffe', 'autre': 'Autre document'}
_ECRITURE = re.compile(r'\b(?:conclusions?(?:\s+(?:n\s*[°o]?\s*\d+|recapitulatives?|en\s+reponse|d.appel|d.intime|responsives?))?|assignation|'
                       r'requete(?:\s+en)?|memoire(?:\s+en)?|note\s+en\s+delibere|plaise\s+au\s+tribunal|plaise\s+a\s+la\s+cour|'
                       r'plaise\s+a\s+monsieur|plaise\s+a\s+madame|par\s+ces\s+motifs)\b')
_ECRITURE_FORTE = re.compile(r'\bplaise\s+(?:au\s+tribunal|a\s+la\s+cour|a\s+monsieur|a\s+madame)\b|\bpar\s+ces\s+motifs\b')
_BORDEREAU = re.compile(r'\bbordereau\s+(?:de\s+)?(?:communication|des?\s+pieces)\b|\bbordereau\s+n\s*[°o]?\s*\d+\b')
_DECISION = re.compile(r'\b(?:ordonnance|jugement|arret|decision)\b.{0,80}\b(?:statuant|ordonnons|disons|dit\s+que|prononce|renvoie\s+l.affaire|'
                       r'par\s+ces\s+motifs)\b|\bordonnance\s+de\s+cloture\b|\bau\s+nom\s+du\s+peuple\s+francais\b')
_AVIS = re.compile(r'\bavis\s+(?:de\s+)?(?:renvoi|fixation|d.audience|de\s+cloture|de\s+calendrier|de\s+deliberation)\b|\bconvocation\b|'
                   r'\bmessage\s+du\s+greffe\b|\bavis\s+rpva\b|\bmise\s+en\s+etat\b.{0,60}\brenvoi')


def plier(texte):
    """Sans accents ni majuscules, apostrophes et tirets typographiques normalisés, espaces réduits."""
    t = ''.join(c for c in unicodedata.normalize('NFKD', str(texte or '').lower()) if not unicodedata.combining(c))
    t = t.replace('\u2019', "'").replace('\u2018', "'").replace('\u2013', '-').replace('\u2014', '-').replace('\u00a0', ' ')
    return re.sub(r'\s+', ' ', t)


def schema(desk):
    desk.db.executescript(SCHEMA)


def empreinte(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


def enregistrer(desk, chemin, data, matter='', nature='note_interne'):
    """Inscrit un fichier déposé par AxiorHub. Jamais bloquant pour le dépôt : une erreur est journalisée."""
    try:
        schema(desk)
        desk.db.execute('INSERT OR REPLACE INTO productions56127(sha256,chemin,matter,nature,cree_le) VALUES(?,?,?,?,?)',
                        (empreinte(data), str(chemin or ''), str(matter or ''), str(nature or ''), desk.now()))
        desk.db.commit()
    except Exception as ex:   # noqa: BLE001 - le registre ne doit jamais empêcher le dépôt d'une note
        try:
            desk.audit('productions56127_inscription_impossible', {'chemin': str(chemin or '')[:200], 'cause': str(ex)[:120]})
        except Exception:   # noqa: BLE001
            pass


def signe_par_axiorhub(texte):
    t = plier(texte)
    return any(s in t for s in SIGNATURES)


def nom_de_note(nom):
    return bool(NOM_NOTE.match(plier(PurePosixPath(str(nom or '')).name)))


def est_production(desk, chemin='', sha256='', texte='', nom=''):
    """Vrai si le document est une production d'AxiorHub : inscrit au registre (chemin ou empreinte), nom d'une note interne, ou
    contenu signé par AxiorHub."""
    if texte and signe_par_axiorhub(texte):
        return True
    if nom_de_note(nom or chemin):
        return True
    if not (chemin or sha256):
        return False
    try:
        schema(desk)
        if sha256 and desk.db.execute('SELECT 1 FROM productions56127 WHERE sha256=?', (str(sha256),)).fetchone():
            return True
        if chemin and desk.db.execute('SELECT 1 FROM productions56127 WHERE chemin=?', (str(chemin),)).fetchone():
            return True
    except Exception:   # noqa: BLE001 - base illisible : on ne conclut pas
        return False
    return False


def nature(texte, nom=''):
    """Nature lue dans le début du contenu (les 6 000 premiers caractères), le nom ne servant qu'à départager. Rend une clé de ``NATURES``."""
    t = plier(texte)[:6000]
    n = plier(PurePosixPath(str(nom or '')).stem)
    if _BORDEREAU.search(t[:600]) and not _ECRITURE_FORTE.search(t):
        return 'bordereau'           # bordereau seul (pièces communiquées), sans écritures
    if _ECRITURE_FORTE.search(t):
        return 'ecriture'
    if _DECISION.search(t):
        return 'decision'
    if _AVIS.search(t[:1500]):
        return 'avis'
    if _ECRITURE.search(t[:800]):
        return 'ecriture'
    if _BORDEREAU.search(t):
        return 'bordereau'
    # Contenu muet (scan sans texte) : le nom départage.
    if re.search(r'\b(?:ccls?|conclusions?|assignation|requete|memoire)\b', n):
        return 'ecriture'
    if re.search(r'\b(?:bcp|bordereau)\b', n):
        return 'bordereau'
    if re.search(r'\b(?:ordonnance|jugement|arret|decision)\b', n):
        return 'decision'
    if re.search(r'\b(?:avis|convocation|renvoi|fixation|cloture)\b', n) and not re.search(r'renvoi\s*(?:apres|apr)\s*cass', n):
        return 'avis'
    return 'autre'

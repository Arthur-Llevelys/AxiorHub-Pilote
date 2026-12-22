"""5.6.117 (lot B, B1) : citations au passage près — document, version, page, positions et extrait exact ; lecteur qui montre le passage.

Décision (cahier 5.6.117, B1, validé le 2026-12-04) : une citation d'une pièce du dossier n'est plus seulement « un passage quelque part dans la
version actuelle » (5.6.109, ``recherche5695.relire_citations``) ; elle garde, en plus :

- le **document** (chemin dans le dossier) et sa **version** (ETag de l'index, celle que l'indexation a lue : ``documents.sqlite3``, table ``docs``) ;
- la **page** quand elle existe : seulement les marques ``[Page N]`` posées par l'extraction des PDF (``documents.extract``). Un Word, un texte
  ou un courriel n'a pas de page : ``page`` vaut alors ``None`` et rien n'est inventé (la position dans le texte suffit) ;
- les **positions** de début et de fin dans le texte extrait de cette version, et l'**extrait exact** (copie des caractères de la source).

Relecture (``relire``) avant tout affichage : dossier lisible par la personne (sinon rien n'est dit de la pièce), pièce non retirée par l'avocat,
pièce encore présente, même version, extrait relu aux mêmes positions (ou, à défaut, une seule fois ailleurs dans la même version : positions
mises à jour). Sinon la citation est « à vérifier » avec son motif ; une pièce modifiée ou retirée perd donc l'étiquette sans qu'aucune donnée
ne soit réécrite pendant la lecture.

Deux libellés distincts, jamais confondus :
- « Citation retrouvée » : contrôle **mécanique** — l'extrait figure dans cette version de la pièce. Il ne dit rien de la portée juridique ;
- « Argument validé par l'avocat » : décision **humaine** (``valider``), enregistrée avec l'argument, la version et l'empreinte de l'extrait ;
  elle ne vaut que pour cette version : une nouvelle version la rend « validée sur une version antérieure, à revoir » (l'historique reste).

Lecteur (``lire_passage``, route ``GET m56117/citations/passage``) : texte de la version citée autour du passage, passage surligné (``<mark>``,
HTML échappé ici), page à ouvrir dans le lecteur PDF intégré. La version d'une pièce n'est relue que dans l'index : si la pièce a changé, la
version citée n'est plus lisible telle quelle ; le lecteur le dit, montre l'extrait conservé tel qu'il a été cité et cherche le passage dans la
version actuelle (jamais présentée comme la version citée).

Limites : pas de lecture des anciennes versions conservées par Nextcloud ; un passage à cheval sur une page est rattaché à sa page de début ;
un passage de moins de 12 caractères utiles n'est jamais « retrouvé » (il prouverait trop peu, même seuil que ``qualite_sources56109``).
Aucun appel réseau, aucun modèle. Écritures (validation de l'avocat) : POST protégé (origine, CSRF), clé d'idempotence, révision attendue
(409), audit.
"""
from html import escape as e
import hashlib
import json
from pathlib import PurePosixPath
import re
import sqlite3
from urllib.parse import urlencode

from .common import Stop

PREFIXE = 'm56117/citations/'
LECTURES = ('passage', 'relire')
ECRITURES = ('valider', 'retirer')
ROLES_ACTION = ('administrateur', 'avocat')
MINIMUM = 12            # caractères utiles d'un extrait (en dessous : jamais « retrouvé »)
CONTEXTE = 600          # caractères montrés avant et après le passage dans le lecteur
EXTRAIT_MAX = 2000
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,120}$')
_PAGE = re.compile(r'\[Page (\d+)\]')
_EQUIVALENTS = {'’': "'", '‘': "'", 'ʼ': "'", '«': '"', '»': '"', '“': '"', '”': '"', '„': '"'}

LIBELLES = {'retrouvee': 'Citation retrouvée', 'a_verifier': 'À vérifier'}
MOTIFS = {
    'acces_non_autorise': 'pièce non accessible avec vos droits',
    'source_retiree': 'pièce retirée par l’avocat',
    'document_absent': 'pièce absente du dossier (déplacée, renommée ou retirée)',
    'document_illisible': 'pièce sans texte lisible',
    'source_modifiee': 'pièce modifiée depuis la citation',
    'passage_non_retrouve': 'passage introuvable dans la pièce',
    'extrait_trop_court': 'extrait trop court pour être contrôlé',
    'passage_reformule': 'aucun extrait identique dans la pièce : passage proche à relire',      # 5.6.128 (P1)
}
AIDE = ('« Citation retrouvée » est un contrôle mécanique : l’extrait figure dans cette version de la pièce. Il ne dit pas que la pièce '
        'soutient l’argument : seul l’avocat valide l’argument.')

EXPORT = (('dossiers', 'arguments_valides_par_l_avocat', 'citations56117_validations', 'desk.sqlite3', 'matter'),)
EXPORT_EXCLUES = (('citations56117_ops', 'Suivi technique du logiciel (reçus d’idempotence des validations), sans contenu propre au cabinet.'),)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS citations56117_validations(id TEXT PRIMARY KEY, matter TEXT NOT NULL, document TEXT NOT NULL, version TEXT NOT NULL,
  page INTEGER, debut INTEGER NOT NULL, fin INTEGER NOT NULL, extrait TEXT NOT NULL, empreinte TEXT NOT NULL, argument TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL DEFAULT 'validee', revision INTEGER NOT NULL DEFAULT 1, par TEXT NOT NULL, le TEXT NOT NULL, retire_par TEXT NOT NULL DEFAULT '',
  retire_le TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS citations56117_validations_dossier ON citations56117_validations(matter, document, etat);
CREATE TABLE IF NOT EXISTS citations56117_ops(acteur TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL, etat TEXT NOT NULL,
  resultat TEXT NOT NULL DEFAULT '{}', le TEXT NOT NULL, PRIMARY KEY(acteur, cle));
'''
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'operation_en_cours': '409 Conflict', 'citation_non_retrouvee': '409 Conflict', 'deja_retiree': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large', 'controle_acces_indisponible': '503 Service Unavailable'}
MESSAGES = {
    'introuvable': 'Pièce ou dossier introuvable, ou non accessible avec vos droits.',
    'role_insuffisant': 'Seuls l’avocat et l’administrateur valident un argument.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
    'version_perimee': 'Cette validation a changé entre-temps : rechargez la page. Rien n’a été modifié.',
    'cle_reutilisee': 'Cette demande a déjà servi pour une autre action : rechargez la page.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'operation_en_cours': 'Cette action est déjà en cours : patientez puis rechargez la page.',
    'citation_non_retrouvee': 'La citation n’est pas retrouvée dans la version actuelle de la pièce : relisez-la avant de valider l’argument.',
    'argument_requis': 'Indiquez l’argument que ce passage soutient.',
    'motif_requis': 'Indiquez pourquoi la validation est retirée.',
    'deja_retiree': 'Cette validation a déjà été retirée.',
    'positions_invalides': 'Citation incomplète : rechargez la page.',
    'requete_trop_longue': 'Demande trop longue.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : réessayez dans un instant. Rien n’a été affiché ni modifié.',
}


# ------------------------------------------------------------------------------------------------ texte et ancrage (sans base)
def normaliser(texte):
    """(texte plié, position d'origine de chaque caractère plié) : espaces réunis, casse pliée, guillemets et apostrophes rapprochés."""
    plie, positions, blanc = [], [], False
    for i, ch in enumerate(str(texte or '')):
        ch = _EQUIVALENTS.get(ch, ch)
        if ch.isspace():
            if plie and not blanc:
                plie.append(' ')
                positions.append(i)
            blanc = True
            continue
        blanc = False
        for c in ch.casefold():
            plie.append(c)
            positions.append(i)
    return ''.join(plie), positions


def _cible(extrait):
    return normaliser(extrait)[0].strip(' "')


def page_de(texte, position):
    """Page d'une position : la dernière marque ``[Page N]`` qui la précède ; ``None`` si le texte n'a pas de pages (Word, texte, courriel)."""
    page = None
    for m in _PAGE.finditer(str(texte or '')[:max(0, int(position))]):
        page = int(m.group(1))
    return page


def _nombre_entier(texte, debut, fin):
    """Refuser une borne qui coupe des chiffres, une décimale ou un groupe de milliers."""
    if debut >= fin:
        return False
    if texte[debut].isdecimal() and debut:
        gauche = texte[max(0, debut - 2):debut]
        if gauche[-1].isdecimal() or re.search(r'\d[.,]$', gauche):
            return False
        if re.search(r'\d[ \u00a0\u202f]$', gauche) and re.match(r'\d{3}(?!\d)', texte[debut:debut + 4]):
            return False
    if texte[fin - 1].isdecimal():
        droite = texte[fin:fin + 5]
        if re.match(r'(?:[.,]?\d|[ \u00a0\u202f]\d{3}(?!\d))', droite):
            return False
    return True


def _occurrence(texte, cible, plie, positions=None):
    """Poursuivre la recherche si la première occurrence ne contient qu'une partie d'un nombre."""
    k = plie.find(cible)
    while k >= 0:
        dernier = k + len(cible) - 1
        a, b = (k, dernier + 1) if positions is None else (positions[k], positions[dernier] + 1)
        if _nombre_entier(texte, a, b):
            return a, b
        k = plie.find(cible, k + 1)
    return None


def ancrer_texte(texte, extrait, debut=None, fin=None):
    """Positions ``(debut, fin)`` de l'extrait dans ``texte`` : d'abord aux positions données (si elles y correspondent encore), sinon la
    première occurrence. ``None`` si l'extrait est trop court ou absent."""
    cible = _cible(extrait)
    if len(cible) < MINIMUM:
        return None
    texte = str(texte or '')
    if isinstance(debut, int) and isinstance(fin, int) and 0 <= debut < fin <= len(texte) and _cible(texte[debut:fin]) == cible and _nombre_entier(texte, debut, fin):
        return debut, fin
    plie, positions = normaliser(texte)
    return _occurrence(texte, cible, plie, positions)


def empreinte(extrait):
    return hashlib.sha256(_cible(extrait).encode('utf-8')).hexdigest()


# ------------------------------------------------------------------------------------------------ lecture de l'index
def _index(desk, index=None):
    if index is not None:
        return index, False
    from .index import DocumentIndex
    return DocumentIndex(desk.c['state_dir']), True


def _fermer(index, ferme):
    if ferme:
        try:
            index.db.close()
        except Exception:   # noqa: BLE001
            pass


def document_indexe(index, mid, document):
    """(texte, version, erreur) de la version indexée du document ; ``None`` si le dossier n'a pas ce document."""
    row = index.db.execute('SELECT text, etag, modified, error FROM docs WHERE matter=? AND path=?', (str(mid), str(document))).fetchone()
    if not row:
        return None
    return str(row[0] or ''), str(row[1] or row[2] or ''), str(row[3] or '')


def ancrer(index, mid, document, extrait, version_attendue=None):
    """Citation ancrée d'un extrait dans la version INDEXÉE d'un document : ``{document, version, page, debut, fin, extrait}`` (extrait exact,
    copié de la source) ; ``None`` si la pièce est absente, sans texte, d'une autre version que celle attendue, ou si l'extrait n'y figure pas."""
    doc = document_indexe(index, mid, document)
    if not doc or not doc[0]:
        return None
    texte, version, _ = doc
    if version_attendue is not None and str(version_attendue) != version:
        return None
    pos = ancrer_texte(texte, extrait)
    if not pos:
        return None
    return {'document': str(document), 'version': version, 'page': page_de(texte, pos[0]), 'debut': pos[0], 'fin': pos[1],
            'extrait': texte[pos[0]:pos[1]][:EXTRAIT_MAX]}


def _entier(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def relire_une(index, mid, c, ecartees=frozenset(), cache=None):
    """Relecture d'une citation ancrée (sans contrôle des droits : ``relire`` les relit avant). Rend la citation avec ``etat``, ``motif``,
    ``libelle`` et, si elle est retrouvée, ses positions et sa page dans la version actuelle."""
    c = c if isinstance(c, dict) else {}
    document, version, extrait = str(c.get('document') or ''), str(c.get('version') or ''), str(c.get('extrait') or '')[:EXTRAIT_MAX]
    base = {'document': document, 'nom': PurePosixPath(document).name, 'version': version, 'page': _entier(c.get('page')),
            'debut': _entier(c.get('debut')), 'fin': _entier(c.get('fin')), 'extrait': extrait}

    def refus(motif):
        return {**base, 'etat': 'a_verifier', 'motif': motif, 'libelle': '%s : %s' % (LIBELLES['a_verifier'], MOTIFS[motif]),
                'palier': 'introuvable' if motif == 'passage_non_retrouve' else ''}
    if len(_cible(extrait)) < MINIMUM:
        return refus('extrait_trop_court')
    if document in ecartees:
        return refus('source_retiree')
    cache = {} if cache is None else cache
    if document not in cache:
        cache[document] = document_indexe(index, mid, document)
    doc = cache[document]
    if doc is None:
        return refus('document_absent')
    texte, courante, _ = doc
    if not texte:
        return refus('document_illisible')
    if not version or version != courante:
        return {**refus('source_modifiee'), 'version_courante': courante}
    from . import paliers56128 as P   # 5.6.128 (P1) : exacte ou à la typographie près, calculé par le code à chaque relecture
    anc = P.ancrer_palier(texte, extrait, base['debut'], base['fin'])
    if not anc:
        palier = str(c.get('palier') or '')
        proche = P.passage_proche(texte, extrait) if palier in ('reformulee', 'non_verifiee') else None
        if proche:                     # citation reformulée (sens jugé là où elle a été produite) : jamais « retrouvée »
            return {**base, 'etat': 'a_verifier', 'motif': 'passage_reformule', 'palier': palier, 'libelle': P.libelle(palier),
                    'proche': {**proche, 'page': page_de(texte, proche['debut'])}}
        return refus('passage_non_retrouve')
    return {**base, 'debut': anc['debut'], 'fin': anc['fin'], 'page': page_de(texte, anc['debut']),
            'extrait': texte[anc['debut']:anc['fin']][:EXTRAIT_MAX], 'etat': 'retrouvee', 'motif': '', 'palier': anc['palier'],
            'libelle': P.libelle(anc['palier'])}


def _masques(desk, acteur, role):
    from .recherche5695 import dossiers_masques
    return dossiers_masques(desk, acteur, role)


def relire(desk, mid, citations, acteur=None, role=None, index=None):
    """Relit chaque citation ancrée avant tout affichage « Citation retrouvée » ; la validation de l'avocat est jointe (``validation``).
    Dossier interdit : toutes « à vérifier » (acces_non_autorise), sans rien relire ni dire de la pièce."""
    from .recherche5695 import pieces_ecartees
    mid = str(mid or '')
    items = [c for c in (citations or []) if isinstance(c, dict)][:200]
    if not mid or mid in _masques(desk, acteur, role):
        return [{'document': '', 'etat': 'a_verifier', 'motif': 'acces_non_autorise',
                 'libelle': '%s : %s' % (LIBELLES['a_verifier'], MOTIFS['acces_non_autorise'])} for _ in items]
    index, ferme = _index(desk, index)
    try:
        ecartees, cache = pieces_ecartees(desk, mid), {}
        out = [relire_une(index, mid, c, ecartees, cache) for c in items]
    finally:
        _fermer(index, ferme)
    for r in out:
        r['validation'] = validation(desk, mid, r)
    return out


# ------------------------------------------------------------------------------------------------ validation de l'argument (décision humaine)
def ensure_schema(desk):
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()


def validation(desk, mid, c):
    """Dernière validation en vigueur de l'avocat pour ce passage (même document, même extrait) : ``None``, ou ``{etat, libelle, argument, par,
    le, revision, id}`` ; ``etat`` vaut ``validee`` pour la même version et ``version_anterieure`` sinon (à revoir, jamais effacée)."""
    if not c or not c.get('document') or not c.get('extrait'):
        return None
    try:
        r = desk.db.execute("SELECT * FROM citations56117_validations WHERE matter=? AND document=? AND empreinte=? AND etat='validee' "
                            'ORDER BY le DESC LIMIT 1', (str(mid), str(c['document']), empreinte(c['extrait']))).fetchone()
    except sqlite3.Error:
        return None
    if not r:
        return None
    meme = str(r['version']) == str(c.get('version') or '') and c.get('etat') == 'retrouvee'
    return {'id': r['id'], 'etat': 'validee' if meme else 'version_anterieure', 'argument': r['argument'], 'par': r['par'], 'le': r['le'],
            'revision': int(r['revision']),
            'libelle': 'Argument validé par l’avocat' if meme else 'Argument validé par l’avocat sur une version antérieure : à revoir'}


def _executer(desk, compte, cle, parametres, fn):
    cle = str(cle or '')
    if not CLE.match(cle):
        raise Stop('cle_requise')
    trace = hashlib.sha256(json.dumps(parametres, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()
    row = desk.db.execute('SELECT empreinte, etat, resultat FROM citations56117_ops WHERE acteur=? AND cle=?', (compte, cle)).fetchone()
    if row:
        if row[0] != trace:
            raise Stop('cle_reutilisee')
        if row[1] == 'fait':
            return {**json.loads(row[2]), 'rejoue': True}
        raise Stop('operation_en_cours')
    desk.db.execute("INSERT INTO citations56117_ops(acteur,cle,empreinte,etat,le) VALUES(?,?,?,'en_cours',?)", (compte, cle, trace, desk.now()))
    desk.db.commit()
    try:
        out = fn()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        desk.db.execute('DELETE FROM citations56117_ops WHERE acteur=? AND cle=?', (compte, cle))   # reçu d'une tentative refusée : rien n'a été fait
        desk.db.commit()
        raise
    desk.db.execute("UPDATE citations56117_ops SET etat='fait', resultat=? WHERE acteur=? AND cle=?", (json.dumps(out, ensure_ascii=False, default=str), compte, cle))
    desk.db.commit()
    return out


def _acces(desk, acteur, mid):
    from . import acces5697
    mid = str(mid or '')[:80]
    try:
        a = acces5697.exiger(desk, acteur, dossier_id=mid)
    except Stop as ex:
        if str(ex) == 'controle_acces_indisponible':
            raise
        raise Stop('introuvable') from None
    if mid in _masques(desk, a.compte, a.role):
        raise Stop('introuvable')
    return a


def valider(desk, acteur, mid, citation, argument, cle, index=None):
    """POST « Valider l'argument » : seulement sur une citation retrouvée dans la version actuelle ; argument obligatoire ; audit."""
    a = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    argument = re.sub(r'\s+', ' ', str(argument or '')).strip()[:1000]
    if not argument:
        raise Stop('argument_requis')
    ensure_schema(desk)

    def faire():
        r = relire(desk, mid, [citation], a.compte, a.role, index)[0]
        if r['etat'] != 'retrouvee':
            raise Stop('citation_non_retrouvee')
        ident = hashlib.sha256(('%s|%s|%s|%s|%s' % (mid, r['document'], r['version'], empreinte(r['extrait']), argument)).encode()).hexdigest()[:32]
        quand = desk.now()
        desk.db.execute('INSERT OR IGNORE INTO citations56117_validations(id,matter,document,version,page,debut,fin,extrait,empreinte,argument,par,le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (ident, str(mid), r['document'], r['version'], r['page'], r['debut'], r['fin'], r['extrait'],
                                                            empreinte(r['extrait']), argument, a.compte, quand))
        desk.db.commit()
        desk.audit('citations56117_argument_valide', {'matter': str(mid), 'document': r['document'], 'version': r['version'], 'par': a.compte})
        return {'id': ident, 'etat': 'validee', 'message': 'Argument validé par l’avocat pour cette version de la pièce.'}
    return _executer(desk, a.compte, cle, {'n': 'valider', 'd': str(mid), 'c': citation, 'a': argument}, faire)


def retirer(desk, acteur, mid, ident, revision, motif, cle):
    """POST « Retirer la validation » : la ligne reste (historique), marquée retirée avec son motif ; révision attendue (409)."""
    a = _acces(desk, acteur, mid)
    if a.role not in ROLES_ACTION:
        raise Stop('role_insuffisant')
    motif = re.sub(r'\s+', ' ', str(motif or '')).strip()[:500]
    if not motif:
        raise Stop('motif_requis')
    ensure_schema(desk)

    def faire():
        r = desk.db.execute('SELECT etat, revision FROM citations56117_validations WHERE id=? AND matter=?', (str(ident or ''), str(mid))).fetchone()
        if not r:
            raise Stop('introuvable')
        if r['etat'] != 'validee':
            raise Stop('deja_retiree')
        if str(revision) != str(r['revision']):
            raise Stop('version_perimee')
        desk.db.execute("UPDATE citations56117_validations SET etat='retiree', revision=revision+1, retire_par=?, retire_le=?, motif=? WHERE id=?",
                        (a.compte, desk.now(), motif, str(ident)))
        desk.db.commit()
        desk.audit('citations56117_validation_retiree', {'matter': str(mid), 'id': str(ident), 'par': a.compte})
        return {'id': str(ident), 'etat': 'retiree', 'message': 'Validation retirée ; elle reste dans l’historique avec votre motif.'}
    return _executer(desk, a.compte, cle, {'n': 'retirer', 'd': str(mid), 'i': str(ident), 'r': str(revision), 'm': motif}, faire)


# ------------------------------------------------------------------------------------------------ lecteur : passage surligné
def _html_passage(texte, debut, fin):
    avant_debut = max(0, debut - CONTEXTE)
    avant = texte[avant_debut:debut]
    apres = texte[fin:fin + CONTEXTE]
    morceau = lambda s: e(_PAGE.sub(lambda m: '\n— page %s —\n' % m.group(1), s)).replace('\n', '<br>')
    return ('<p class="c117-contexte">%s%s<mark class="c117-mark" id="c117-passage" tabindex="-1">%s</mark>%s%s</p>' % (
        '… ' if avant_debut else '', morceau(avant), morceau(texte[debut:fin]), morceau(apres), ' …' if fin + CONTEXTE < len(texte) else ''))


def lien(prefix, mid, c, libelle=None, cls=''):
    """Lien « source » qui ouvre le passage dans le lecteur du dossier (``v56117-revue.js``) ; sans script, il ouvre le document."""
    from .fiche460 import doc_href
    doc = str(c.get('document') or '')
    page = c.get('page')
    href = prefix + doc_href(doc, mid) + ('#page=%d' % page if isinstance(page, int) and page > 1 else '')
    attrs = {'data-c117-citation': json.dumps({k: c.get(k) for k in ('document', 'version', 'page', 'debut', 'fin', 'extrait', 'palier')
                                               if k != 'palier' or c.get(k)}, ensure_ascii=False),
             'data-c117-d': str(mid)}
    texte = libelle or ('%s%s' % (PurePosixPath(doc).name, (', p. %d' % page) if isinstance(page, int) else ''))
    return '<a class="c117-source%s" href="%s" %s>%s</a>' % ((' ' + cls) if cls else '', e(href, quote=True),
                                                            ' '.join('%s="%s"' % (k, e(v, quote=True)) for k, v in attrs.items()), e(texte))


def _aide():
    from .paliers56128 import AIDE as aide_paliers   # 5.6.128 (P1) : l'aide décrit les paliers
    return aide_paliers


def lire_passage(desk, acteur, prefix, mid, citation, index=None):
    """GET : ce que le lecteur montre d'une citation (droits relus d'abord : même 404 neutre). Jamais d'écriture."""
    a = _acces(desk, acteur, mid)
    c = citation if isinstance(citation, dict) else {}
    if not c.get('document'):
        raise Stop('introuvable')
    from .apercu5679 import _matter_file, kind_of
    try:
        _, chemin = _matter_file(desk, mid, c['document'])
    except Stop:
        raise Stop('introuvable') from None
    index, ferme = _index(desk, index)
    try:
        r = relire(desk, mid, [c], a.compte, a.role, index)[0]
        doc = document_indexe(index, mid, chemin)
        out = {'document': chemin, 'nom': PurePosixPath(chemin).name, 'etat': r['etat'], 'motif': r['motif'], 'libelle': r['libelle'],
               'palier': r.get('palier') or '',
               'validation': r.get('validation'), 'page': r.get('page'), 'version_citee': str(c.get('version') or ''),
               'version_courante': doc[1] if doc else '', 'kind': kind_of(chemin), 'aide': _aide(), 'html': '', 'note': '',
               'fichier_url': '', 'extrait': str(c.get('extrait') or '')[:EXTRAIT_MAX], 'peut_valider': a.role in ROLES_ACTION,
               'citation': {k: r.get(k) for k in ('document', 'version', 'page', 'debut', 'fin', 'extrait')}}
        if kind_of(chemin) == 'pdf':
            out['fichier_url'] = prefix + '/dossier/fichier?' + urlencode({'matter': str(mid), 'path': chemin})
        if r['etat'] == 'retrouvee':
            out['html'] = _html_passage(doc[0], r['debut'], r['fin'])
            out['note'] = 'Version citée de la pièce (la version actuelle du dossier)%s.' % ((', page %d' % r['page']) if r.get('page') else '')
            return out
        if r['motif'] == 'passage_reformule' and doc and doc[0]:   # 5.6.128 (P1) : citation et passage proche, côte à côte
            p = r['proche']
            out['html'] = ('<p class="c117-cite"><strong>Citation telle qu’elle a été écrite :</strong> <q>%s</q></p>'
                           '<p class="c117-avis">Aucun extrait identique dans la pièce. Passage le plus proche%s, dont le sens est à vérifier :</p>'
                           % (e(out['extrait']), (' (page %d)' % p['page']) if p.get('page') else '')) + _html_passage(doc[0], p['debut'], p['fin'])
            out['page'] = p.get('page')
            out['note'] = '%s : %s.' % (r['libelle'], MOTIFS['passage_reformule'])
            return out
        if r['motif'] in ('acces_non_autorise', 'source_retiree', 'document_absent'):
            out['note'] = 'La pièce ne peut pas être ouverte ici : %s.' % MOTIFS[r['motif']]
            out['fichier_url'] = ''
            return out
        out['html'] = '<p class="c117-cite"><strong>Extrait tel qu’il a été cité :</strong> <q>%s</q></p>' % e(out['extrait'])
        if doc and doc[0]:
            pos = ancrer_texte(doc[0], out['extrait'])
            if pos:
                out['html'] += ('<p class="c117-avis">Dans la version actuelle de la pièce, le même extrait se trouve ici%s :</p>' % (
                    (' (page %d)' % page_de(doc[0], pos[0])) if page_de(doc[0], pos[0]) else '')) + _html_passage(doc[0], pos[0], pos[1])
                out['page'] = page_de(doc[0], pos[0])
            else:
                out['html'] += '<p class="c117-avis">Cet extrait n’a pas été retrouvé dans la version actuelle de la pièce.</p>'
        if r['motif'] == 'source_modifiee':
            out['note'] = ('La pièce a changé depuis la citation : la version citée n’est plus celle du dossier. La citation n’est plus '
                           '« retrouvée » tant qu’elle n’a pas été relue.')
        else:
            out['note'] = 'Citation à vérifier : %s.' % MOTIFS.get(r['motif'], r['motif'])
        return out
    finally:
        _fermer(index, ferme)


# ------------------------------------------------------------------------------------------------ routes
def message(code):
    return MESSAGES.get(code, 'Demande refusée.')


def allowed(role, method, api):
    """``standalone_auth.allowed`` : lectures pour tout rôle authentifié (dossier relu par le service) ; écritures : avocat et administrateur."""
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    return method == 'POST' and (reste in ECRITURES and role in ROLES_ACTION or reste == 'relire')


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _citation_args(args):
    try:
        c = json.loads(str(args.get('c') or '{}'))
    except ValueError:
        c = {}
    return c if isinstance(c, dict) else {}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste not in LECTURES + ECRITURES:
            raise Stop('introuvable')
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant' if method == 'POST' and reste in ECRITURES else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _json(lire_passage(desk, acteur, prefix, str(args.get('d') or ''), _citation_args(args)))
        from .web440 import check_post
        d = check_post(env, auth)
        mid = str(d.get('d') or '')
        if reste == 'relire':
            _acces(desk, acteur, mid)
            liste = d.get('citations') if isinstance(d.get('citations'), list) else []
            return _json({'citations': relire(desk, mid, liste, acteur[0], acteur[1])})
        if reste == 'valider':
            c = d.get('citation')
            if isinstance(c, str):
                try:
                    c = json.loads(c)
                except ValueError:
                    c = {}
            return _json(valider(desk, acteur, mid, c if isinstance(c, dict) else {}, d.get('argument'), d.get('cle')))
        return _json(retirer(desk, acteur, mid, d.get('validation'), d.get('version'), d.get('motif'), d.get('cle')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('dossier_reserve', 'dossier_absent', 'acteur_requis', 'fichier_hors_dossier'):
            code = 'introuvable'
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))

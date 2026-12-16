"""Relecture locale dans la vue scindée. Aucun moteur, aucun appel réseau.

Un rapprochement doit être relu. Il ne prouve ni la portée de l'extrait, ni
l'exhaustivité de l'index. Une révision résulte d'un texte saisi par l'avocat.
"""
from contextlib import closing, contextmanager
from decimal import Decimal
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
from types import SimpleNamespace
import unicodedata
import uuid

from . import acces5697, citations56117, docx_suivi56122 as Word, etatdoc56117
from .common import Stop, clean_path, load_matters

MAX_SOURCE = 240000
MAX_BLOCS = 1500
MAX_ALERTES = 24
MAX_CHOIX = 120
MAX_PARAGRAPHE = 1800

MESSAGES = {
    'revue_modifiee': 'La pièce, la copie ou la sélection a changé. Relancez la comparaison avant de modifier le projet.',
    'revue_dossier': 'Choisissez un document rattaché à un dossier accessible.',
    'revue_absente': 'Pièce indisponible dans cet index. Actualisez le dossier puis relancez la comparaison.',
    'revue_index': 'Index local indisponible. Actualisez le dossier ou relisez le projet seul.',
    'revue_incomplete': 'Lecture partielle, erreur ou texte inexploitable. Vérifiez la pièce et son OCR.',
    'revue_limite': 'Le document dépasse la limite de cette relecture locale. Vérifiez-le dans l’éditeur.',
    'revue_texte': 'Saisissez une autre rédaction sur un paragraphe simple, sans retour à la ligne.',
    'revue_choix': 'Sélectionnez une pièce ou le projet seul.',
}
STATUTS = {'revue_dossier': '404 Not Found', 'revue_absente': '404 Not Found', 'revue_modifiee': '409 Conflict',
           'revue_index': '503 Service Unavailable'}


def _id(*items):
    return hashlib.sha256(json.dumps(items, ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()


def _racines(desk):
    return [(clean_path(m['path']), m['id']) for m in load_matters(desk.c, unfiltered=True) if m.get('path')]


def _appartient(racines, mid, path):
    # Le registre non filtré écarte aussi les sous-dossiers réservés imbriqués.
    try:
        if not mid or not path or clean_path(path) != path:
            return False
    except (Stop, TypeError):
        return False
    parents = [(len(r), m) for r, m in racines if path.startswith(r.rstrip('/') + '/')]
    if not parents:
        return False
    longueur = max(n for n, _ in parents)
    return {m for n, m in parents if n == longueur} == {mid}


def acces(desk, s, acteur):
    from .web440 import allowed_path
    if not s or s['owner'] != acteur[0] or not s['matter']:
        raise Stop('revue_dossier')
    if not acces5697.peut_lire_dossier(desk, acteur, s['matter']):
        raise Stop('revue_dossier')
    roots = _racines(desk)
    if not _appartient(roots, s['matter'], allowed_path(desk, s['path'])):
        raise Stop('revue_dossier')
    return roots


@contextmanager
def _index(desk):
    try:
        chemin = Path(desk.c['state_dir'], 'documents.sqlite3').resolve()
        with closing(sqlite3.connect(chemin.as_uri() + '?mode=ro', uri=True, timeout=.5)) as db:
            db.execute('BEGIN')
            yield SimpleNamespace(db=db)
    except (sqlite3.Error, OSError) as exc:
        raise Stop('revue_index') from exc


def _liste(index, s, racines):
    # Pas de chemin fourni par le navigateur. Un identifiant ne confère aucun droit.
    rows = index.db.execute("""SELECT path,etag,modified,error,length(CAST(text AS BLOB)) FROM docs
        WHERE matter=? AND path<>? ORDER BY modified DESC,path LIMIT 501""", (s['matter'], s['path'])).fetchall()
    choix = []
    for path, tag, modified, error, length in rows[:500]:
        if 'enregistre' in s.keys() and path == s['enregistre']:
            continue
        if not _appartient(racines, s['matter'], path) or str(error or '').startswith('representation_secondaire'):
            continue
        revision = _id(tag, modified, length, error)
        key = _id(s['id'], s['matter'], path, revision)
        label = ' / '.join(PurePosixPath(path).parts[-2:])
        choix.append(dict(id=key, nom=label, date=str(modified or '')[:32],
                          disponible=bool(length and not error and length <= 4*MAX_SOURCE), path=path, revision=revision))
    return choix[:MAX_CHOIX], len(choix) > MAX_CHOIX or len(rows) > 500


def pieces(desk, s, acteur):
    racines = acces(desk, s, acteur)
    with _index(desk) as index:
        choix, borne = _liste(index, s, racines)
    for ligne in choix:
        ligne.pop('path')
        ligne.pop('revision')
    return {'pieces': choix, 'limite': borne}


def _source(desk, s, racines, key, prefix):
    from .fiche460 import doc_href
    from .web440 import allowed_path
    with _index(desk) as index:
        rows, _ = _liste(index, s, racines)
        item = next((r for r in rows if r['id'] == key), None)
        if not item:
            raise Stop('revue_absente')
        path = allowed_path(desk, item['path'])
        if not item['disponible']:
            raise Stop('revue_incomplete')
        taille = index.db.execute('SELECT length(text) FROM docs WHERE matter=? AND path=?', (s['matter'], path)).fetchone()
        if taille and (taille[0] or 0) > MAX_SOURCE:
            raise Stop('revue_limite')
        st = etatdoc56117.etat_document(desk, s['matter'], path, index=index)
        d = citations56117.document_indexe(index, s['matter'], path)
        if not d or not st.get('complet') or d[2] or not d[0].strip():
            raise Stop('revue_incomplete')
        return d[0], {'nom': item['nom'], 'date': item['date'], 'ouvrir': prefix + doc_href(path, s['matter'])}


def _normal(t):
    return ''.join(c for c in unicodedata.normalize('NFD', t.casefold()) if not unicodedata.combining(c))


# On ne rapproche que deux valeurs d'un même champ et d'une même unité.
# Un libellé et plusieurs valeurs possibles ne donnent jamais un remplacement automatique.
CHAMPS = (
    ('Dette brute', r'\bdette (?:financiere )?brute\b', 'eur'),
    ('Dette nette', r'\bdette (?:financiere )?nette\b', 'eur'),
    ('Prix des titres', r'\bprix (?:des titres|de cession)\b', 'eur'),
    ('Trésorerie disponible', r'\btresorerie disponible\b', 'eur'),
    ('BFR réel', r'\bbfr reel\b', 'eur'),
    ('BFR cible', r'\bbfr cible\b', 'eur'),
    ('Disponibilité', r'\bdisponibilite\b', 'pct'),
    ('Délai de restitution', r'\b(?:export|restitution|reversibilite)\b', 'jours'),
)
EUROS = re.compile(r'(?<![\d.,-])(?<!\d )(?<!\d\u00a0)(?<!\d\u202f)(?<!- )(?<!− )(?<!−)(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d{1,15})(?:[,.](\d{1,2}))?\s*(?:€|eur(?:os?)?\b)', re.I)
NOMBRES = {'sept': 7, 'dix': 10, 'quinze': 15, 'vingt': 20, 'trente': 30, 'soixante': 60}
JOURS = re.compile(r'(?<![\w-])(\d{1,3}|sept|dix|quinze|vingt|trente|soixante)\s+jours?\b(?:\s+(calendaires?|ouvres?|ouvrables?|francs?))?')
TAUX = re.compile(r'(?<![\d.,-])(\d{1,3}(?:[.,]\d{1,4})?)\s*%')


def _valeur(t, unite):
    if unite == 'eur':
        if re.search(r'[-−]\s*\d', t):
            return None
        found = EUROS.findall(t)
        if len(found) == 1:
            return Decimal(re.sub(r'\s', '', found[0][0]) + '.' + (found[0][1] or '0')), '€'
    elif unite == 'pct':
        found = TAUX.findall(t)
        if len(found) == 1:
            return Decimal(found[0].replace(',', '.')), '%'
    else:
        found = JOURS.findall(t)
        if len(found) == 1:
            nombre, nature = found[0]
            return int(NOMBRES.get(nombre, nombre)), 'jours ' + nature.rstrip('s')
    return None


def _phrases(t):
    # Une ligne de PDF n'est pas nécessairement une phrase. On garde l'extrait
    # original, y compris les sauts de ligne, pour que le lecteur le retrouve.
    debut = 0
    for m in re.finditer(r'[.!?;](?=\s|$)|\[Page \d+\]|\n[ \t\r]*\n|\Z', t):
        fin = m.end() if m.group() in ('.','!','?',';') else m.start()
        texte = t[debut:fin]
        if texte.strip() and len(texte) <= 900:
            yield debut, texte.strip(), ' '.join(_normal(texte).split())
        debut = m.end()


def _faits(t):
    for pos, original, norm in _phrases(t):
        if re.search(r'\b(?:omet|omettait|hausse de|baisse de|majoration de|variation de|ecart de|augmente[e]? de|diminue[e]? de)\b', norm):
            continue
        champs = [(label, unite) for label, motif, unite in CHAMPS if re.search(motif, norm)]
        if len(champs) == 1:
            label, unite = champs[0]
            v = _valeur(norm, unite)
            if v is not None:
                yield label, v, pos, original


def _alerte(b, motif, conseil, extrait='', page=None):
    t = b['text']
    return dict(bloc=b['block_id'], titre=motif, projet=t[:MAX_PARAGRAPHE], question=conseil,
                extrait=extrait, page=page, modifiable=bool(b['simple'] and len(t) <= MAX_PARAGRAPHE and
                not re.search(r'[\r\n\t]', t)))


def _risques(b):
    t = _normal(b['text'])
    if re.search(r'\[(?:a completer|a verifier|date|montant|nom)\b|«\s*a completer\s*»|_{4,}', t):
        yield _alerte(b, 'Champ à compléter', 'La donnée est-elle vérifiée et la mention provisoire retirée ?')
    if re.search(r'\b(?:seuil confidentiel|plafond interne|instruction interne|note interne au cabinet|ne pas communiquer'
                 r'|plafond (?:de negociation|maximal|autorise)|reserve confidentielle|marge de negociation|position de repli|prix plancher'
                 r'|a usage interne|strictement confidentiel|confidentiel cabinet)\b', t):
        yield _alerte(b, 'Mention interne possible', 'Vérifier le destinataire. Une suppression en suivi des modifications reste lisible dans Word.')
    if re.search(r'\bdette nette\b.{0,60}(?:\+|plus|augmentee de)\s*(?:la )?tresorerie\b', t):
        yield _alerte(b, 'Trésorerie potentiellement comptée deux fois', 'La définition de la dette nette déduit-elle déjà la trésorerie ? Refaire le calcul avant de corriger.')


def analyser(blocs, texte):
    """Repères mécaniques en français, aucun avis sur la valeur probante."""
    if len(blocs) > MAX_BLOCS or sum(len(b['text']) for b in blocs) > MAX_SOURCE or len(texte) > MAX_SOURCE:
        raise Stop('revue_limite')
    faits = {}
    doute = None
    for pos, phrase, norm in _phrases(texte):
        if not doute and re.search(r'\b(?:ne permet pas de trancher|origine indeterminee|causes? possibles?|sans pouvoir conclure)\b', norm):
            doute = (pos, phrase)
    for label, v, pos, phrase in _faits(texte):
        if label not in faits:
            faits[label] = (v, pos, phrase)
        elif faits[label] and faits[label][0] != v:
            faits[label] = None
    out = []
    for b in blocs:
        out.extend(_risques(b))
        if doute and re.search(r'\b(?:infiltration|humidite|desordre)s?\b', _normal(b['text'])) and re.search(
                r'\b(?:provient|proviennent|resulte|resultent|imputable|imputables|cause certaine)\b', _normal(b['text'])):
            out.append(_alerte(b, 'Origine du désordre à discuter', 'La pièce tranche-t-elle la cause ? Présenter séparément les hypothèses concurrentes.',
                               doute[1], citations56117.page_de(texte, doute[0])))
        for label, val, _, _ in _faits(b['text']):
            other = faits.get(label)
            if other and val[1] == other[0][1] and val[0] != other[0][0]:
                question = ('Même définition et même date de référence ? Vérifier le calcul du prix et les autres documents qui en dépendent.'
                            if val[1] == '€' else 'La pièce est-elle une proposition ou un accord ? Vérifier la priorité du contrat sur les annexes.')
                out.append(_alerte(b, label + ' à rapprocher', question,
                                   other[2], citations56117.page_de(texte, other[1])))
        if len(out) > MAX_ALERTES:
            break
    return out[:MAX_ALERTES], len(out) > MAX_ALERTES


def comparer(desk, s, acteur, key, prefix=''):
    racines = acces(desk, s, acteur)
    if not isinstance(key, str) or not key:
        raise Stop('revue_choix')
    texte, origine = ('', None) if key == 'projet' else _source(desk, s, racines, key, prefix)
    # Préserver la typographie, les champs et les annotations. Un seul segment
    # de texte simple est modifiable ici, les autres sont ouverts en lecture.
    bloc = []
    for p in Word.paragraphes(Word.lire(s['docx'])[1]):
        xml = p['xml']
        simple = (p['simple'] and len(re.findall(r'<w:r[ >]', xml)) == 1
                  and len(re.findall(r'<w:t[ >]', xml)) == 1 and
                  not re.search(r'<w:(?:drawing|bookmark|comment|footnote|endnote|tab|br|sym|pict|instrText)', xml))
        bloc.append(dict(block_id='b%d' % p['index'], text=p['texte'], simple=simple))
    alertes, limite = analyser(bloc, texte)
    # Lie le clic au propriétaire, au projet complet, à la pièce et à l'alerte.
    empreinte = _id(s['owner'], s['id'], s['version'], s['updated'], hashlib.sha256(s['docx']).hexdigest(), key, texte)
    for n, a in enumerate(alertes):
        a['id'] = _id(empreinte, n, a)
    return dict(alertes=alertes, limite=limite, piece=origine, version=s['version'],
                avertissement='Contrôle ciblé. Vérifiez l’original, les dates et le contexte. Un écart peut être intentionnel. '
                              'Les révisions Word gardent le texte supprimé.')


def corriger(desk, s, acteur, data):
    """Recalcul intégral avant l'écriture. Le navigateur ne fournit ni ancre, ni chemin."""
    from . import vue_scindee56122 as vue
    texte = data.get('texte')
    if not isinstance(texte, str) or not texte.strip() or len(texte) > MAX_PARAGRAPHE or re.search(r'[\x00-\x1f\ud800-\udfff\ufffe\uffff]', texte):
        raise Stop('revue_texte')
    try:
        etat = comparer(desk, s, acteur, data.get('piece'))
    except Stop as erreur:
        if str(erreur) in ('revue_absente', 'revue_incomplete'):
            raise Stop('revue_modifiee') from erreur
        raise
    a = next((a for a in etat['alertes'] if a['id'] == data.get('alerte')), None)
    if not a:
        raise Stop('revue_modifiee')
    if not a['modifiable'] or texte.strip() == a['projet'].strip():
        raise Stop('revue_texte')
    op = dict(action='replace_text', block_id=a['bloc'], expected=a['projet'], replacement=texte)
    did = uuid.uuid4().hex
    now = desk.now()
    with desk.db:
        # Opération conditionnelle. Un autre onglet ne doit pas écraser le travail.
        changement = desk.db.execute('UPDATE vs56122_sessions SET updated=updated WHERE id=? AND owner=? AND version=? AND docx=?',
                                     (s['id'], acteur[0], s['version'], s['docx']))
        if changement.rowcount != 1:
            raise Stop('revue_modifiee')
        acces(desk, s, acteur)
        desk.db.execute('INSERT INTO vs56122_demandes VALUES(?,?,?,?,?,?,?,?,?)',
                        (did, s['id'], 'Révision manuelle après relecture', 'revue', 'pret',
                         json.dumps({'summary': a['titre'], 'impacts': [], 'limites': []}), s['version'], now, now))
        vue._enregistrer_props(desk, s, did, [([op], 'Correction saisie après relecture')])
        pid = desk.db.execute('SELECT id FROM vs56122_propositions WHERE demande=?', (did,)).fetchone()[0]
        return vue._decider(desk, s, pid, 'appliquer', auteur='Relecture du cabinet')

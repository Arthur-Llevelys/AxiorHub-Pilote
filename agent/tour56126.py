"""5.6.126 (lot TN) : tour de négociation — le contrat revenu de l'autre partie, révision par révision, puis notre tour suivant en révisions Word.

Avant (5.6.121 à 5.6.126, lot WR) : « Relire ce contrat » lisait le texte tel qu'il résulte des révisions (insertions de l'autre partie lues
comme du texte ordinaire, suppressions disparues, auteurs perdus) ; ``negociation56122`` comparait le contrat revenu aux positions du dossier,
sans playbook ni modèle.

Désormais, quand le contrat confié porte des révisions d'un AUTRE auteur qu'AxiorHub :

1. **Lecture** (``changements``) : chaque paragraphe touché par l'autre partie devient un changement — clause, texte avant, texte proposé,
   auteurs, date, nombre de révisions ; un déplacement (``w:moveFrom`` / ``w:moveTo``) est signalé et traité par commentaire seulement.
2. **Avis** : rapprochement du playbook du droit du dossier (``trames_defaut56121.playbook_pour``) et de la mémoire des négociations
   (``negociation56122`` : une formulation déjà refusée qui revient est signalée « à refuser », critique) ; le modèle propose, pour chaque
   changement, accepter, refuser ou contre-proposer, avec le motif destiné à l'autre partie. Les données internes du playbook (seuil, repli,
   motif interne, acceptable) et les limites du mandat ne sortent jamais dans un motif (contrôle ``playbook5689._fuite``).
3. **Tour suivant** (``produire``) : un NOUVEAU fichier Word, l'original n'est jamais écrasé.
   - accepté : la révision de l'autre partie est intégrée au texte (acceptée) ;
   - refusé : le texte qu'elle avait inséré est supprimé EN RÉVISION par AxiorHub, le texte qu'elle avait supprimé est rétabli EN RÉVISION,
     motif en commentaire — l'autre partie voit ce qui est refusé ;
   - contre-proposition : sa version est intégrée, puis notre texte est écrit en révision (seul l'écart) avec le motif en commentaire ;
     un paragraphe qui ne se révise pas proprement reçoit la contre-proposition en commentaire, jamais une écriture approximative ;
   - à décider (sans avis, ou modèle indisponible) : ses révisions restent telles quelles, le point figure au tableau interne.
4. **Historique** (``tours56126``) : numéro du tour, décisions et auteur, par contrat du dossier.

Rien n'est envoyé ; le tableau des décisions est un document interne du cabinet.
"""
from datetime import datetime, timezone
from html import unescape
import io
import json
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile

from . import docx_suivi56122 as S
from .common import Stop, fold

NOTRE_AUTEUR = S.AUTEUR
DECISIONS = ('accepter', 'refuser', 'contre', 'a_decider')
LIBELLES = {'accepter': 'Accepté', 'refuser': 'Refusé', 'contre': 'Contre-proposition', 'a_decider': 'À décider'}
MAX_CHANGEMENTS = 80
SCHEMA = '''
CREATE TABLE IF NOT EXISTS tours56126(id TEXT PRIMARY KEY, matter TEXT NOT NULL, contrat TEXT NOT NULL, numero INTEGER NOT NULL, le TEXT NOT NULL,
    auteur TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', resultat TEXT NOT NULL DEFAULT '', decisions TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS tours56126_contrat ON tours56126(matter, contrat, numero);
'''
EXPORT = (('dossiers', 'tours_de_negociation', 'tours56126', 'desk.sqlite3', 'matter'),)
SYSTEME = ('Tu prépares, pour un avocat, sa réponse à un contrat que l’autre partie a renvoyé avec ses modifications. Réponds par un objet JSON '
           '{"avis":[...],"questions":[...]}. Pour chaque changement fourni (identifiant « id ») : decision (« accepter », « refuser » ou « contre »), '
           'texte_contre (texte COMPLET du paragraphe que nous proposons, seulement pour « contre »), motif_externe (une ou deux phrases courtoises '
           'destinées à l’autre partie, sans jamais reprendre une donnée interne : seuil, repli, limite, position de négociation), regle (clé du '
           'playbook concernée, si une s’applique), risque (faible, moyen, eleve, bloquant). Fonde chaque avis sur le playbook et la mémoire du '
           'dossier fournis ; une formulation déjà refusée par le client qui revient se refuse. Un changement purement rédactionnel et neutre '
           's’accepte. Ne traite que les changements fournis.')
SCHEMA_SORTIE = {'type': 'object', 'properties': {'avis': {'type': 'array'}, 'questions': {'type': 'array'}}, 'required': ['avis']}

_REV = re.compile(r'<(/?)w:(ins|del|moveFrom|moveTo)\b([^>]*?)(/?)>')
_TEXTE = re.compile(r'<w:t(?:\s[^>]*)?>([^<]*)</w:t>|<w:delText(?:\s[^>]*)?>([^<]*)</w:delText>|<w:tab/>|<w:br/>')
_TITRE = re.compile(r'^\s*(?:article|art\.|clause|section|chapitre|titre)\s+[\w.]+|^\s*\d+(?:\.\d+)*\s*[-–—.)]?\s+\S', re.I)


def _attr(attrs, nom):
    m = re.search(r'w:%s="([^"]*)"' % nom, attrs or '')
    return unescape(m.group(1)) if m else ''


def _etranger(attrs, nos_auteurs):
    auteur = fold(_attr(attrs, 'author')).strip()
    return auteur not in {fold(x).strip() for x in nos_auteurs}


def _elements(px, nos_auteurs):
    """Révisions de premier niveau du paragraphe : (début, fin, genre, attributs, début intérieur, fin intérieure, étrangère) ; les marques de
    paragraphe (élément vide dans ``w:rPr`` de ``w:pPr``) ont début intérieur = fin intérieure = None."""
    out, pile = [], []
    for m in _REV.finditer(px):
        fermant, genre, attrs, vide = m.group(1), m.group(2), m.group(3), m.group(4)
        if fermant:
            if pile:
                d = pile.pop()
                if not pile:
                    out.append((d[0], m.end(), d[1], d[2], d[3], m.start(), _etranger(d[2], nos_auteurs)))
        elif vide:
            if not pile:
                out.append((m.start(), m.end(), genre, attrs, None, None, _etranger(attrs, nos_auteurs)))
        else:
            pile.append((m.start(), genre, attrs, m.end()))
    return out


def _vues(px, nos_auteurs):
    """(texte avant l'autre partie, texte qu'elle propose) : avant = sans ses insertions, avec ses suppressions ; proposé = sans aucune suppression."""
    avant, apres, pile = [], [], []
    pos = 0
    jetons = sorted([(m.start(), 'rev', m) for m in _REV.finditer(px)] + [(m.start(), 'txt', m) for m in _TEXTE.finditer(px)], key=lambda x: x[0])
    for _p, genre, m in jetons:
        if genre == 'rev':
            if m.group(4):
                continue
            if m.group(1):
                if pile:
                    pile.pop()
            else:
                pile.append((m.group(2), _etranger(m.group(3), nos_auteurs)))
            continue
        g = m.group(0)
        texte = '\t' if g == '<w:tab/>' else '\n' if g == '<w:br/>' else unescape(m.group(1) if m.group(1) is not None else m.group(2))
        insertions = [e for e in pile if e[0] in ('ins', 'moveTo')]
        suppressions = [e for e in pile if e[0] in ('del', 'moveFrom')]
        if not any(e[1] for e in insertions) and all(e[1] for e in suppressions):
            avant.append(texte)
        if not suppressions and m.group(2) is None:
            apres.append(texte)
        pos = _p
    return ''.join(avant), ''.join(apres)


def _titre_de(p):
    t = p['texte'].strip()
    return bool(t) and len(t) <= 120 and (bool(re.search(r'Heading|Titre|Title', p['style'] or '')) or bool(_TITRE.match(t)))


def changements(raw, nos_auteurs=(NOTRE_AUTEUR,)):
    """Changements de l'autre partie, paragraphe par paragraphe (liste vide : aucune révision d'un autre auteur)."""
    _z, xml = S.lire(raw)
    out, clause = [], ''
    for p in S.paragraphes(xml):
        if _titre_de(p):
            clause = p['texte'].strip()[:160]
        elems = [x for x in _elements(p['xml'], nos_auteurs) if x[6]]
        if not elems:
            continue
        avant, apres = _vues(p['xml'], nos_auteurs)
        dates = sorted(_attr(x[3], 'date') for x in elems if _attr(x[3], 'date'))
        marque = next((x[2] for x in elems if x[4] is None), None)
        out.append({'id': 'c%d' % p['index'], 'index': p['index'], 'clause': clause or 'Préambule', 'avant': avant, 'apres': apres,
                    'auteurs': sorted({_attr(x[3], 'author') or 'auteur inconnu' for x in elems}), 'date': dates[-1] if dates else '',
                    'revisions': len(elems), 'marque': marque, 'deplacement': any(x[2] in ('moveFrom', 'moveTo') for x in elems)})
        if len(out) >= MAX_CHANGEMENTS:
            break
    return out


def a_des_revisions_etrangeres(raw, nos_auteurs=(NOTRE_AUTEUR,)):
    try:
        _z, xml = S.lire(raw)
    except Stop:
        return False
    return any(_etranger(m.group(3), nos_auteurs) for m in _REV.finditer(xml) if not m.group(1))


# ---------------------------------------------------------------------------------------------------------------- écriture du tour suivant
def _en_supprime(inner):
    return (inner.replace('<w:t>', '<w:delText>').replace('<w:t ', '<w:delText ').replace('</w:t>', '</w:delText>')
            .replace('<w:instrText', '<w:delInstrText').replace('</w:instrText>', '</w:delInstrText>'))


def _en_insere(inner):
    return (inner.replace('<w:delText>', '<w:t>').replace('<w:delText ', '<w:t ').replace('</w:delText>', '</w:t>')
            .replace('<w:delInstrText', '<w:instrText').replace('</w:delInstrText>', '</w:instrText>'))


def _resoudre(px, decision, nos_auteurs, rev, auteur, date, limites):
    """Accepte (accepter, contre) ou refuse en révision (refuser) les révisions étrangères du paragraphe."""
    attrs = lambda: ' w:id="%d" w:author="%s" w:date="%s"' % (rev(), S._esc(auteur), date)   # noqa: E731
    for debut, fin, genre, at, i0, i1, etrangere in sorted(_elements(px, nos_auteurs), key=lambda x: -x[0]):
        if not etrangere or genre not in ('ins', 'del'):
            continue
        if i0 is None:   # marque de paragraphe
            if decision == 'refuser':
                px = px[:fin] + ('<w:del%s/>' if genre == 'ins' else '<w:ins%s/>') % attrs() + px[fin:]
            elif genre == 'ins':
                px = px[:debut] + px[fin:]
            else:
                limites.append('Paragraphe fusionné par l’autre partie : la fusion reste à accepter dans Word.')
            continue
        dedans = px[i0:i1]
        if decision == 'refuser':
            nouveau = (px[debut:i0] + '<w:del%s>' % attrs() + _en_supprime(dedans) + '</w:del>' + px[i1:fin]) if genre == 'ins' \
                else '<w:ins%s>' % attrs() + _en_insere(dedans) + '</w:ins>'
        else:
            nouveau = dedans if genre == 'ins' else ''
        px = px[:debut] + nouveau + px[fin:]
    return px


def _archive(z, parties):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dest:
        for info in z.infolist():
            dest.writestr(info, parties[info.filename])
    return out.getvalue()


def produire(raw, avis, nos_auteurs=(NOTRE_AUTEUR,), auteur=NOTRE_AUTEUR, quand=None):
    """Tour suivant : ``avis`` = {id du changement : {'decision', 'texte_contre', 'motif'}} ; rend (octets, bilan)."""
    z, xml = S.lire(raw)
    paras = S.paragraphes(xml)
    date = S._quand(quand)
    commentaires = z.read(S.COMMENTAIRES).decode('utf-8') if S.COMMENTAIRES in z.namelist() else ''
    compteur = [max(S._ids(xml) + S._ids(commentaires) + [0])]

    def rev():
        compteur[0] += 1
        return compteur[0]
    bilan = {'acceptes': [], 'refuses': [], 'contre': [], 'contre_en_commentaire': [], 'a_decider': [], 'limites': []}
    par_index = {p['index']: p for p in paras}
    nouveaux = {}
    for cid, a in avis.items():
        idx = int(cid[1:]) if re.fullmatch(r'c\d+', str(cid)) else -1
        p = par_index.get(idx)
        if p is None:
            continue
        decision = a.get('decision') if a.get('decision') in DECISIONS else 'a_decider'
        if decision == 'a_decider':
            bilan['a_decider'].append(cid)
            continue
        nouveaux[idx] = _resoudre(p['xml'], 'refuser' if decision == 'refuser' else 'accepter', nos_auteurs, rev, auteur, date, bilan['limites'])
    morceaux, pos = [], 0
    for p in paras:
        if p['index'] in nouveaux:
            morceaux += [xml[pos:p['debut']], nouveaux[p['index']]]
            pos = p['fin']
    morceaux.append(xml[pos:])
    xml1 = ''.join(morceaux)
    try:
        ET.fromstring(xml1.encode('utf-8'))
    except ET.ParseError:
        raise Stop('document_word_resultat_invalide') from None
    parties = {n: z.read(n) for n in z.namelist()}
    parties[S.DOCUMENT] = xml1.encode('utf-8')
    etape1 = _archive(z, parties)
    _z1, xml_1 = S.lire(etape1)
    apres = {p['index']: p for p in S.paragraphes(xml_1)}
    ops, en_commentaire = [], []
    for cid, a in avis.items():
        idx = int(cid[1:]) if re.fullmatch(r'c\d+', str(cid)) else -1
        p, decision = apres.get(idx), a.get('decision')
        if p is None or decision not in ('accepter', 'refuser', 'contre'):
            continue
        motif = str(a.get('motif') or '').strip()
        if decision == 'accepter':
            bilan['acceptes'].append(cid)
            continue
        if decision == 'refuser':
            bilan['refuses'].append(cid)
            if motif:
                ops.append({'action': 'add_comment', 'block_id': 'b%d' % idx, 'expected': p['texte'], 'replacement': 'Modification non acceptée. ' + motif})
            continue
        contre = str(a.get('texte_contre') or '').strip()
        if contre and contre != p['texte'] and S.revisable(p, contre):
            ops.append({'action': 'revise_paragraph', 'block_id': 'b%d' % idx, 'expected': p['texte'], 'replacement': contre})
            bilan['contre'].append(cid)
            if motif:
                ops.append({'action': 'add_comment', 'block_id': 'b%d' % idx, 'expected': p['texte'], 'replacement': 'Contre-proposition. ' + motif})
        else:
            bilan['contre_en_commentaire'].append(cid)
            en_commentaire.append(cid)
            ops.append({'action': 'add_comment', 'block_id': 'b%d' % idx, 'expected': p['texte'],
                        'replacement': ('Contre-proposition, non écrite dans le texte : « %s »' % contre) + ((' ' + motif) if motif else '')})
    sortie = etape1
    if ops:
        try:
            sortie = S.appliquer(etape1, ops, auteur=auteur, quand=quand)
        except Stop as ex:
            bilan['limites'].append('Contre-propositions et motifs non écrits dans le Word (%s) : ils figurent au tableau du tour.' % ex)
    if nouveaux and sortie is etape1:
        try:
            sortie = S.activer_suivi(sortie)
        except Stop:
            pass
    return sortie, bilan


# ---------------------------------------------------------------------------------------------------------------- avis préalable (sans IA)
def _memoire(desk, matter):
    try:
        from . import negociation56122 as N
        N.schema(desk)
        return [dict(r) for r in desk.db.execute("SELECT nature, sujet, texte FROM hv11_positions WHERE matter=? AND etat='active'", (matter,))]
    except Exception:   # noqa: BLE001 — mémoire illisible : l'avis se fait sans elle, la limite est dite par l'appelant
        return []


def refus_revenus(chg, memoire):
    """Formulations déjà refusées qui reviennent dans le texte proposé (rapprochement exact, normalisé)."""
    out = []
    t = fold(chg['apres'])
    for m in memoire:
        if m.get('nature') == 'refus' and len(fold(m.get('texte') or '').strip()) >= 12 and fold(m['texte']).strip() in t:
            out.append(m['sujet'])
    return out


def regle_pour(chg, regles):
    for r in regles:
        if r.get('mots') and re.search(r['mots'], fold(chg['clause'] + ' ' + chg['apres'][:300])):
            return r
    return None


def charge_modele(chgs, pb, memoire):
    return {'changements': [{k: c[k] for k in ('id', 'clause', 'avant', 'apres')} for c in chgs],
            'playbook': [{k: r.get(k, '') for k in ('cle', 'clause_type', 'position', 'acceptable', 'repli', 'risque', 'motif', 'seuil')} for r in pb['regles']],
            'memoire_du_dossier': [{'nature': m['nature'], 'sujet': m['sujet'], 'texte': m['texte']} for m in memoire if m.get('nature') != 'limite'],
            'droit_applicable': pb.get('contexte', '')}


def controler_avis(data, chgs, pb, memoire):
    """Avis du modèle contrôlés : identifiant connu, décision valide, contre-proposition non vide, motif sans donnée interne ni limite du mandat."""
    from . import playbook5689 as P
    connus = {c['id']: c for c in chgs}
    regles = {r['cle']: r for r in pb['regles']}
    secrets = [s for r in pb['regles'] for s in P.secrets_regle(r)] + [m['texte'] for m in memoire if m.get('nature') == 'limite' and m.get('texte')]
    avis, ecartes, retires = {}, 0, 0
    for a in (data.get('avis') or [])[:MAX_CHANGEMENTS]:
        if not isinstance(a, dict) or a.get('id') not in connus or a.get('decision') not in ('accepter', 'refuser', 'contre'):
            ecartes += 1
            continue
        if a['decision'] == 'contre' and not str(a.get('texte_contre') or '').strip():
            ecartes += 1
            continue
        motif = str(a.get('motif_externe') or '').strip()[:1000]
        if motif and P._fuite(motif, secrets):
            motif, retires = '', retires + 1
        regle = regles.get(a.get('regle'))
        avis[a['id']] = {'decision': a['decision'], 'texte_contre': str(a.get('texte_contre') or '').strip()[:4000], 'motif': motif,
                         'risque': a.get('risque') if a.get('risque') in P.RISQUES else (regle or {}).get('risque', 'moyen'),
                         'regle': (regle or {}).get('titre') or (regle or {}).get('cle') or ''}
    return avis, ecartes, retires


def avis_preliminaire(chgs, pb, memoire):
    """Sans modèle : un refus déjà opposé qui revient → « refuser » ; le reste « à décider »."""
    out = {}
    for c in chgs:
        revenus = refus_revenus(c, memoire)
        if revenus:
            out[c['id']] = {'decision': 'refuser', 'texte_contre': '', 'motif': '', 'risque': 'eleve',
                            'regle': 'Refus déjà opposé : %s' % ', '.join(revenus[:3])}
        else:
            r = regle_pour(c, pb['regles'])
            out[c['id']] = {'decision': 'a_decider', 'texte_contre': '', 'motif': '', 'risque': (r or {}).get('risque', 'moyen'),
                            'regle': (r or {}).get('titre') or (r or {}).get('cle') or ''}
    return out


# ---------------------------------------------------------------------------------------------------------------- historique
def schema(desk):
    desk.db.executescript(SCHEMA)
    desk.db.commit()


def cle_contrat(chemin):
    nom = re.sub(r'\.(docx|doc)$', '', str(chemin).rsplit('/', 1)[-1], flags=re.I)
    nom = re.sub(r'\s*[—-]\s*(révisé par axiorhub|tour \d+.*|version .*)$', '', nom, flags=re.I)
    return fold(nom).strip()[:200]


def numero_suivant(desk, matter, contrat):
    schema(desk)
    r = desk.db.execute('SELECT MAX(numero) FROM tours56126 WHERE matter=? AND contrat=?', (matter, contrat)).fetchone()
    return int((r[0] if r else 0) or 0) + 1


def inscrire(desk, matter, contrat, numero, auteur, source, resultat, decisions):
    schema(desk)
    desk.db.execute('INSERT INTO tours56126(id,matter,contrat,numero,le,auteur,source,resultat,decisions) VALUES(?,?,?,?,?,?,?,?,?)',
                    (uuid.uuid4().hex, matter, contrat, numero, datetime.now(timezone.utc).isoformat(timespec='seconds'), auteur, source, resultat,
                     json.dumps(decisions, ensure_ascii=False)))
    desk.db.commit()


def historique(desk, matter, contrat):
    schema(desk)
    return [{'numero': r['numero'], 'le': r['le'], 'auteur': r['auteur'], 'resultat': r['resultat'],
             'decisions': json.loads(r['decisions'] or '[]')}
            for r in desk.db.execute('SELECT * FROM tours56126 WHERE matter=? AND contrat=? ORDER BY numero', (matter, contrat))]

"""5.6.122 (lot MT3, cahier 5.6.122 « Modèles d'actes du cabinet ») : les blancs d'un modèle Word deviennent des zones à remplir.

Constat (modèles du cabinet, 2026-12-13) : les blancs sont surtout des pointillés et des mots entre crochets ; aucune zone « axh:… ». Ici :
- ``reperer`` relève chaque blanc qui tient dans UN passage de texte (``w:r`` à un seul ``w:t``, hors champ, lien, contrôle de contenu ou
  révision) : pointillés (« ...... », « …… », « ____ »), « [●] », « […] », « [MOT EN CAPITALES] », « XXX », « (à compléter) », marqueurs de
  pseudonymisation (« [SOCIETE_7] ») ; propose pour chacun un NOM de champ, un LIBELLÉ et un TYPE (texte, date, montant) à partir du mot
  entre crochets ou du contexte (« au capital de … euros » → capital, montant ; « demeurant … » → adresse ; « né(e) le … » → date de
  naissance) ; un même contexte ou un même mot entre crochets donne le même champ (une seule question, la même valeur partout). Aucun modèle
  d'IA : règles seulement ; l'avocat relit et corrige le tableau.
- ``transformer`` découpe chaque passage visé (avant, zone, après : même mise en forme) et pose un contrôle de contenu ``axh:<nom>`` (libellé
  en ``w:alias``) autour du blanc, sans toucher au reste du fichier ; le résultat est relu par ``modele_docx56109.inspecter`` (zones
  admissibles) avant d'être rendu. Un blanc partagé entre plusieurs passages n'est jamais aplati : il est signalé.
"""
from html import unescape
import io
import re
import unicodedata
import zipfile

from .common import Stop

MAX_BLANCS = 600
BLANC = re.compile(r'(?P<points>\.{4,}|…{2,}|_{4,})|(?P<puce>\[\s*(?:[●•■▪]|\.{2,}|…+)\s*\])|(?P<marqueur>\[[A-Z]{2,}(?:_[A-Z]+)*_\d{1,4}\])'
                   r'|(?P<mot>\[[A-ZÉÈÀÂÎÔÛÇ][A-ZÉÈÀÂÎÔÛÇa-zéèàâîôûç0-9\'’ /.,-]{1,48}\])|(?P<xxx>\bX{3,}\b)|(?P<acompleter>\(?\s*[àa] compl[ée]ter\s*\)?)')
# 5.6.124 (audit B123-07) : UNE définition d'un champ laissé à compléter dans un livrable (conclusions, courrier, pièce remise), partagée par
# le contrôle des conclusions (conclusions56123) et « Vérifier avant remise » (controle_envoi56122) : « [À COMPLÉTER] », « [À COMPLÉTER :
# numéro RG] », « [À VÉRIFIER : …] », « [À CONFIRMER : …] », « [TBD] », « [XXX] », « [●] », « […] », « XXX ». Comparaison après pliage.
A_COMPLETER = re.compile(r'\[\s*(?:a (?:completer|verifier|confirmer|preciser)(?:\s*:\s*[^\]\n]{1,200})?|tbd|tbc|xxx+|x{3,}|[●•■▪]|…+|\.{3,})\s*\]'
                         r'|\bx{3,}\b', re.IGNORECASE)


def champs_non_completes(texte):
    """Champs laissés à compléter dans un texte (tels qu'écrits, après pliage) ; liste vide si aucun."""
    from .common import fold
    return [m.group(0) for m in A_COMPLETER.finditer(fold(str(texte or '')))][:50]


COMPLEXES = ('<w:hyperlink', '<w:fldSimple', '<w:sdt', '<w:ins ', '<w:ins>', '<w:del ', '<w:del>', '<w:smartTag', '<w:customXml')
# mots du contexte → (nom, libellé, type) ; le premier motif trouvé (le plus proche du blanc) l'emporte
CONTEXTE = (
    (r'\bcapital(?: social)?(?: de| est fixe a| s.eleve a)$', 'capital', 'Capital social', 'montant'),
    (r'(?:\beuros?|\beur|€)$', 'montant', 'Montant', 'montant'),
    (r'\b(?:somme|prix|montant|valeur nominale|nominal)(?: de| est de| global de| unitaire de)?$', 'montant', 'Montant', 'montant'),
    (r'\b(?:ne|nee|ne\(e\)|nes?) le$', 'date_naissance', 'Date de naissance', 'date'),
    (r'\b(?:ne|nee|ne\(e\)|nes?) le\s*\S*,? a$', 'lieu_naissance', 'Lieu de naissance', 'texte'),
    (r'\b(?:demeurant|domicilie|domiciliee|residant)(?: ensemble)?(?: au| a| :)?$', 'adresse', 'Adresse', 'texte'),
    (r'\bsiege(?: social)?(?: est fixe)?(?: au| a| :)?$', 'siege', 'Siège social', 'texte'),
    (r'\b(?:immatricule|immatriculee) au (?:rcs|registre du commerce et des societes) de$', 'rcs_ville', 'Greffe (ville du RCS)', 'texte'),
    (r'\b(?:sous le )?(?:numero|n°|no)(?: unique d.identification| siren| rcs)?(?: :)?$', 'numero', 'Numéro', 'texte'),
    (r'\b(?:denomination|denomination sociale)(?: :)?$', 'denomination', 'Dénomination', 'texte'),
    (r'\b(?:nombre de|soit)$', 'nombre', 'Nombre', 'texte'),
    (r'\bfait a$', 'lieu', 'Lieu', 'texte'),
    (r'\b(?:le|en date du|date du)$', 'date', 'Date', 'date'),
    (r'\b(?:monsieur|madame|m\.|mme|maitre|me)$', 'nom', 'Nom', 'texte'),
    (r'\b(?:president|presidente|gerant|gerante|directeur general)(?: :)?$', 'dirigeant', 'Dirigeant', 'texte'),
)
# 5.6.122 (lot MT, documents pseudonymisés) : un marqueur précédé d'un article (« la [PERSONNE_7] », « une [SOCIETE_3] ») est souvent un
# mot courant masqué à tort par l'anonymiseur : signalé dans le tableau, où l'avocat peut le remplacer par un TEXTE FIXE (jamais deviné ici)
DETERMINANT = re.compile(r"(?:\b(?:la|le|les|une|un|des|du|au|aux|cette|ce|cet|sa|son|ses|leur|leurs|societe a|de la)|\b[ld]')\s*$")
DATE_APRES = re.compile(r'^\s*(?:19|20)\d{2}\b')
EUROS_APRES = re.compile(r'^\s*(?:euros?|eur|€)\b', re.I)


def _plat(t):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKD', str(t or '')).encode('ascii', 'ignore').decode('ascii').lower()).strip()


def slug(texte, maxi=40):
    s = re.sub(r'[^a-z0-9]+', '_', _plat(texte)).strip('_')
    s = re.sub(r'_+', '_', s)[:maxi].strip('_') or 'champ'
    return s if s[0].isalpha() else 'c_' + s


def _lire(raw):
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        return z, z.read('word/document.xml').decode('utf-8')
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        raise Stop('document_word_illisible') from None


def _zones_interdites(xml):
    """Positions où un passage ne doit pas être découpé : champs, liens, contrôles de contenu, révisions."""
    out = []
    for tag in ('w:hyperlink', 'w:fldSimple', 'w:sdt', 'w:ins', 'w:del', 'w:smartTag', 'w:customXml'):
        pile = []
        for m in re.finditer(r'<(/?)%s(?=[\s>/])[^>]*?(/?)>' % tag, xml):
            if m.group(1):
                if pile:
                    out.append((pile.pop(), m.end()))
            elif not m.group(2):
                pile.append(m.start())
    return sorted(out)


def _dans(pos, plages):
    return any(a <= pos < b for a, b in plages)


_RUN = re.compile(r'<w:r(?:\s[^>]*)?>((?:(?!</w:r>).)*?)</w:r>', re.S)
_T = re.compile(r'<w:t(?:\s[^>]*)?>([^<]*)</w:t>')


def _runs_simples(xml):
    """(début, fin, rPr, texte) de chaque passage à un seul ``w:t`` (et rien d'autre que ses propriétés)."""
    interdites = _zones_interdites(xml)
    for m in _RUN.finditer(xml):
        corps = m.group(1)
        rpr = re.match(r'\s*(<w:rPr>.*?</w:rPr>)?\s*', corps, re.S)
        reste = corps[rpr.end():] if rpr else corps
        t = _T.fullmatch(reste.strip())
        if not t or _dans(m.start(), interdites):
            continue
        yield m.start(), m.end(), (rpr.group(1) or '') if rpr else '', unescape(t.group(1))


def _paragraphe_de(xml, pos):
    debut = xml.rfind('<w:p ', 0, pos)
    debut = max(debut, xml.rfind('<w:p>', 0, pos))
    fin = xml.find('</w:p>', pos)
    if debut < 0 or fin < 0:
        return ''
    return unescape(''.join(_T.findall(xml[debut:fin])))


def _proposer(genre, blanc, avant, apres):
    """(nom, libellé, type) proposés pour un blanc."""
    if genre in ('mot', 'marqueur'):
        mot = blanc.strip('[] ')
        nom = slug(mot)
        type_ = 'date' if re.search(r'date', _plat(mot)) else ('montant' if re.search(r'montant|prix|capital|somme|euros?', _plat(mot)) else 'texte')
        lisible = re.sub(r'_+', ' ', mot).strip()
        lisible = lisible[:1].upper() + lisible[1:].lower() if lisible.isupper() or genre == 'marqueur' else lisible
        return nom, lisible, type_
    av = re.sub(r'[\s,;]+$', '', _plat(avant)[-60:])
    for motif, nom, libelle, type_ in CONTEXTE:
        if re.search(motif, av):
            if type_ == 'texte' and EUROS_APRES.match(apres):
                type_ = 'montant'
            return nom, libelle, type_
    if EUROS_APRES.match(apres):
        return 'montant', 'Montant', 'montant'
    mots = [m for m in re.findall(r'[a-z]{3,}', av) if m not in ('les', 'des', 'aux', 'par', 'pour', 'dans', 'sur', 'avec', 'une', 'est', 'sont', 'qui', 'que')]
    if mots:
        libelle = ' '.join(mots[-3:])
        return slug(libelle), libelle[:1].upper() + libelle[1:], 'texte'
    return 'champ', 'Champ à compléter', 'texte'


def reperer(raw):
    """Blancs du modèle : liste de ``{id, nom, libelle, type, blanc, contexte, genre}`` dans l'ordre du document, et blancs non
    transformables (partagés entre plusieurs passages) comptés à part."""
    _z, xml = _lire(raw)
    out, vus = [], {}
    for debut, _fin, _rpr, texte in _runs_simples(xml):
        for m in BLANC.finditer(texte):
            genre = m.lastgroup
            paragraphe = _paragraphe_de(xml, debut)
            pos = paragraphe.find(texte)
            avant = (paragraphe[:pos] if pos >= 0 else '') + texte[:m.start()]
            apres = texte[m.end():] + (paragraphe[pos + len(texte):] if pos >= 0 else '')
            nom, libelle, type_ = _proposer(genre, m.group(0), avant, apres)
            # un même mot entre crochets = un même champ ; deux pointillés = deux champs (deux associés, deux dates…) : l'avocat les
            # réunit en leur donnant le même nom dans le tableau
            cle_ctx = (genre, _plat(m.group(0))) if genre in ('mot', 'marqueur') else None
            if cle_ctx and cle_ctx in vus:
                nom, libelle, type_ = vus[cle_ctx]
            else:
                existants = {x['nom'] for x in out}
                if nom in existants and not cle_ctx:
                    n = 2
                    while '%s_%d' % (nom, n) in existants:
                        n += 1
                    nom, libelle = '%s_%d' % (nom, n), '%s (%d)' % (libelle, n)
                if cle_ctx:
                    vus[cle_ctx] = (nom, libelle, type_)
            out.append({'id': 'z%d' % len(out), 'nom': nom, 'libelle': libelle[:120], 'type': type_, 'blanc': m.group(0)[:60], 'genre': genre,
                        'contexte': (avant[-60:] + ' ▮ ' + apres[:40]).strip(),
                        'famille': nom if genre in ('mot', 'marqueur') else re.sub(r'_\d+$', '', nom),
                        'suspect': genre == 'marqueur' and bool(DETERMINANT.search(_plat(avant)[-30:] + ' '))})
            if len(out) >= MAX_BLANCS:
                return out
    return out


def _sdt(nom, libelle, rpr, texte):
    return ('<w:sdt><w:sdtPr><w:alias w:val="%s"/><w:tag w:val="axh:%s"/></w:sdtPr><w:sdtContent><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>'
            '</w:sdtContent></w:sdt>') % (_esc(libelle), nom, rpr, _esc(texte))


def _esc(t):
    return str(t).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _run(rpr, texte):
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, _esc(texte)) if texte else ''


NOM_VALIDE = re.compile(r'[a-z][a-z0-9_]{0,55}')


def transformer(raw, choix):
    """``choix`` : liste de ``{id, nom, libelle, garder}`` (ids de ``reperer``). Rend les octets du modèle avec ses zones ``axh:…``, relus par
    ``modele_docx56109.inspecter`` ; un nom invalide arrête tout, rien n'est écrit."""
    from . import modele_docx56109 as M
    z, xml = _lire(raw)
    voulus = {}
    for c in choix or []:
        if not isinstance(c, dict) or not c.get('garder'):
            continue
        fixe = c.get('fixe')
        if isinstance(fixe, str) and fixe.strip():
            fixe = re.sub(r'\s+', ' ', fixe).strip()
            if len(fixe) > 200 or any(ord(ch) < 32 for ch in fixe):
                raise Stop('texte_fixe_invalide')
            voulus[str(c.get('id'))] = (None, fixe)          # mot masqué à tort : réécrit tel que l'avocat l'a tapé, sans zone
            continue
        nom = str(c.get('nom') or '').strip()
        if not NOM_VALIDE.fullmatch(nom):
            raise Stop('nom_de_champ_invalide')
        voulus[str(c.get('id'))] = (nom, re.sub(r'\s+', ' ', str(c.get('libelle') or nom)).strip()[:120])
    if not voulus:
        raise Stop('aucun_blanc_retenu')
    compte, morceaux, curseur, n = {}, [], 0, 0
    for debut, fin, rpr, texte in list(_runs_simples(xml)):
        pieces, pos, touche = [], 0, False
        for m in BLANC.finditer(texte):
            ident = 'z%d' % n
            n += 1
            if ident not in voulus:
                continue
            nom, libelle = voulus[ident]
            if nom is None:
                pieces.append(_run(rpr, texte[pos:m.start()] + libelle))
                pos, touche = m.end(), True
                continue
            compte[nom] = compte.get(nom, 0) + 1
            tag = nom if compte[nom] == 1 else '%s__%d' % (nom, compte[nom])
            pieces.append(_run(rpr, texte[pos:m.start()]))
            pieces.append(_sdt(tag, libelle, rpr, m.group(0)))
            pos, touche = m.end(), True
        if touche:
            pieces.append(_run(rpr, texte[pos:]))
            morceaux.append(xml[curseur:debut])
            morceaux.append(''.join(pieces))
            curseur = fin
    morceaux.append(xml[curseur:])
    nouveau = ''.join(morceaux).encode('utf-8')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dest:
        for info in z.infolist():
            dest.writestr(info, nouveau if info.filename == 'word/document.xml' else z.read(info.filename))
    octets = out.getvalue()
    if not compte:                           # seulement des textes fixes : modèle de référence corrigé, sans zone
        M._ouvrir(octets)
        return octets, {'champs': [], 'zones': [], 'libelles': {}}
    analyse = M.inspecter(octets)            # zones admissibles, paquet relu ; refus motivé sinon
    return octets, analyse


MAX_CHAMPS = 300


def familles(reperes):
    """Blancs regroupés par famille de nom (``nom``, ``nom_2``… ; un même mot entre crochets) : ``[{base, libelle, ids}]`` dans l'ordre du
    document ; sert au tableau de relecture (« même valeur partout » ou « une valeur par blanc »)."""
    out, index = [], {}
    for x in reperes:
        base = x.get('famille') or re.sub(r'_\d+$', '', x['nom'])
        if base not in index:
            index[base] = len(out)
            out.append({'base': base, 'libelle': re.sub(r' \(\d+\)$', '', x['libelle']), 'ids': [], 'suspects': 0, 'genre': x['genre']})
        out[index[base]]['ids'].append(x['id'])
        out[index[base]]['suspects'] += int(bool(x.get('suspect')))
    return out


# ------------------------------------------------------------------------------------------------ modèles importés (lot MC) : relecture et zones
def pour_modele(desk, acteur, ident):
    """Blancs d'un modèle importé « à relire » (lot MC), pour le tableau de relecture : avocat ou administrateur."""
    from . import modeles_cadre56121 as MC
    a = MC._acteur(acteur)
    if a.role not in MC.ROLES_DECISION:
        raise Stop('role_insuffisant')
    row = MC._ligne(desk, ident)
    if row['etat'] != 'a_relire':
        raise Stop('deja_decide')
    reperes = reperer(MC._octets(desk, row))
    return {'id': row['id'], 'revision': row['revision'], 'blancs': reperes, 'familles': familles(reperes), 'max_champs': MAX_CHAMPS}


def appliquer(desk, acteur, data):
    """Pose les zones choisies dans le modèle importé : l'original est conservé à côté (jamais effacé), le modèle devient « à remplir »
    (zones relues par ``modele_docx56109.inspecter``) et reste à accepter par l'avocat. Version attendue ; journal."""
    from . import modeles_cadre56121 as MC
    import hashlib
    import json
    a = MC._acteur(acteur)
    if a.role not in MC.ROLES_DECISION:
        raise Stop('role_insuffisant')
    row = MC._ligne(desk, data.get('id'))
    if row['etat'] != 'a_relire':
        raise Stop('deja_decide')
    if str(data.get('revision', '')) != str(row['revision']):
        raise Stop('version_perimee')
    choix = data.get('choix')
    if not isinstance(choix, list) or len(choix) > MAX_BLANCS:
        raise Stop('choix_invalides')
    raw = MC._octets(desk, row)
    octets, analyse = transformer(raw, choix)
    if len(analyse['champs']) > MAX_CHAMPS:
        raise Stop('trop_de_champs')
    if len(octets) > MC.MAX_DOCX:
        raise Stop('taille_docx')
    from .pause5629 import checkpoint
    checkpoint(desk)
    racine = MC._racine(desk)
    avant = racine / (row['id'] + '.avant-zones.docx')
    if not avant.exists():
        MC._ecrire_prive(avant, raw)
    p = json.loads(row['proposition'] or '{}')
    types = {x.get('nom'): x.get('type') for x in reperer(raw)}
    p.update({'zones': analyse['champs'][:60], 'blancs': 0, 'libelles': analyse.get('libelles', {}),
              'types': {c: types.get(c, 'texte') for c in analyse['champs']}, 'zones_posees': len(analyse['zones'])})
    p['remarques'] = [r for r in p.get('remarques') or [] if not r.startswith('Zones posées')] + [
        'Zones posées à partir des blancs : %d zone(s), %d question(s) dans le formulaire. Original conservé.' % (len(analyse['zones']), len(analyse['champs']))]
    fixes = sum(1 for c in choix if isinstance(c, dict) and c.get('garder') and isinstance(c.get('fixe'), str) and c['fixe'].strip())
    if fixes:
        p['remarques'].append('%d mot(s) masqué(s) à tort remplacé(s) par le texte fixe que vous avez saisi.' % fixes)
    sha = hashlib.sha256(octets).hexdigest()
    MC._ecrire_prive(racine / (row['id'] + '.docx'), octets)
    cur = desk.db.execute('UPDATE modeles_cadre56121 SET sha256=?, taille=?, remplissable=?, proposition=?, revision=revision+1 WHERE id=? AND revision=?',
                          (sha, len(octets), int(bool(analyse['champs'])), json.dumps(p, ensure_ascii=False), row['id'], row['revision']))
    if not cur.rowcount:
        MC._ecrire_prive(racine / (row['id'] + '.docx'), raw)
        raise Stop('version_perimee')
    desk.db.commit()
    desk.audit('modeles_cadre56121_zones', {'id': row['id'], 'zones': len(analyse['zones']), 'champs': len(analyse['champs']), 'owner': a.compte})
    return {**MC.public(MC._ligne(desk, row['id'])),
            'message': '%d zone(s) posée(s), %d question(s) : relisez puis acceptez le modèle.' % (len(analyse['zones']), len(analyse['champs']))}

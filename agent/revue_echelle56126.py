"""5.6.126 (lot RT, priorité 3) : revue tabulaire à l'échelle — exports Excel et Word, points saillants, coût annoncé.

Complète la revue des documents (``revue56117``, portée à 500 pièces par revue) :
- **Export Excel** (``.xlsx``, une feuille, sans dépendance) : une ligne par pièce, pour chaque question la réponse et son état, l'extrait
  cité ; la colonne « Pièce » porte un lien vers la pièce dans AxiorHub quand l'adresse du serveur est connue. Cellules en texte seulement
  (jamais une formule : une réponse commençant par « = » reste du texte).
- **Export Word** (``.docx``) : points saillants puis tableau de synthèse (pièce, puis réponse et état par question).
- **Points saillants** (``points_saillants``) : rédigés par le programme à partir des SEULES cellules « Vérifié dans la source » (réponses
  identiques regroupées, nombre de pièces, pièces citées) ; les cellules à relire, indéterminées ou non lues sont seulement comptées.
  Aucun modèle : rien n'est affirmé qui ne soit dans une cellule vérifiée.
- **Coût annoncé avant lancement** (``annonce``) : nombre de pièces à remplir, modèle du dossier (local ou fournisseur d'API), et pour un
  fournisseur d'API un plafond de coût (texte transmis borné par pièce, tarif connu du modèle) ; inconnu : dit tel quel.
Filtres (état, question, mot) et ouverture de la pièce sur l'extrait : dans la vue (``v56117-revue.js``).
"""
import io
import re
import zipfile
from html import escape as e

from .common import fold

ETATS_ORDRE = ('verifie', 'a_relire', 'absent', 'indetermine', 'non_lu')
MAX_POINTS = 6
CAR_PAR_JETON = 3
JETONS_SORTIE_PAR_PIECE = 1200


def _nettoyer(texte, n=4000):
    texte = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', ' ', str(texte or ''))
    return texte[:n]


# ------------------------------------------------------------------------------------------------ points saillants
def points_saillants(g):
    """Par question : réponses vérifiées regroupées (même texte, casse et accents ignorés), du plus fréquent au moins fréquent."""
    out = []
    for i, q in enumerate(g['questions']):
        groupes, autres = {}, {}
        for ligne in g['lignes']:
            c = ligne['cellules'][i]
            etat = c.get('etat') or ''
            if etat == 'verifie' and str(c.get('reponse') or '').strip():
                cle = fold(re.sub(r'\s+', ' ', c['reponse'])).strip(' .')
                grp = groupes.setdefault(cle, {'reponse': c['reponse'].strip(), 'pieces': []})
                grp['pieces'].append(ligne['document']['nom'])
            elif etat:
                autres[etat] = autres.get(etat, 0) + 1
        tries = sorted(groupes.values(), key=lambda x: (-len(x['pieces']), fold(x['reponse'])))
        out.append({'question': q['libelle'], 'verifiees': sum(len(x['pieces']) for x in tries), 'reponses': tries[:MAX_POINTS],
                    'autres_reponses': max(0, len(tries) - MAX_POINTS), 'non_verifiees': autres})
    return out


def texte_points(points):
    from .revue56117 import ETATS
    lignes = []
    for p in points:
        if not p['verifiees']:
            lignes.append('%s : aucune réponse vérifiée dans la source.' % p['question'])
        else:
            details = ' ; '.join('« %s » (%d pièce%s : %s)' % (r['reponse'][:200], len(r['pieces']), '' if len(r['pieces']) == 1 else 's',
                                                               ', '.join(r['pieces'][:4]) + (' …' if len(r['pieces']) > 4 else '')) for r in p['reponses'])
            if p['autres_reponses']:
                details += ' ; %d autre(s) réponse(s)' % p['autres_reponses']
            lignes.append('%s — %d pièce(s) vérifiée(s) : %s.' % (p['question'], p['verifiees'], details))
        if p['non_verifiees']:
            lignes.append('   Non compté : ' + ', '.join('%s %d' % (ETATS.get(k, k).lower(), n) for k, n in sorted(p['non_verifiees'].items())) + '.')
    return lignes


# ------------------------------------------------------------------------------------------------ export Excel (écriture minimale, sans dépendance)
def _col(n):
    s = ''
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cellule(ref, texte, style=0):
    texte = _nettoyer(texte, 32000)
    return '<c r="%s" t="inlineStr"%s><is><t xml:space="preserve">%s</t></is></c>' % (ref, ' s="%d"' % style if style else '', e(texte, quote=False))


def xlsx(g, lien_piece=None):
    """Octets d'un classeur d'une feuille. ``lien_piece(chemin)`` : adresse absolue de la pièce, ou ``None``."""
    from .revue56117 import ETATS
    entetes = ['Pièce', 'État de lecture']
    for q in g['questions']:
        entetes += [q['libelle'], q['libelle'] + ' — état', q['libelle'] + ' — extrait']
    rangees = ['<row r="1">' + ''.join(_cellule('%s1' % _col(i), h, 1) for i, h in enumerate(entetes)) + '</row>']
    liens = []
    for n, ligne in enumerate(g['lignes'], 2):
        st = ligne['document']
        valeurs = [st['nom'], st.get('libelle') or st.get('etat_libelle') or st.get('etat') or '']
        for c in ligne['cellules']:
            valeurs += [c.get('reponse') or '', ETATS.get(c.get('etat') or '', c.get('etat') or ''), (c.get('source') or {}).get('extrait') or '']
        rangees.append('<row r="%d">' % n + ''.join(_cellule('%s%d' % (_col(i), n), v) for i, v in enumerate(valeurs)) + '</row>')
        url = lien_piece(st['chemin']) if lien_piece else None
        if url and url.startswith(('https://', 'http://')):
            liens.append(('A%d' % n, url))
    largeurs = ''.join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (i + 1, i + 1, 40 if i == 0 else 28) for i in range(len(entetes)))
    hyper = ''
    rels = ''
    if liens:
        hyper = '<hyperlinks>' + ''.join('<hyperlink ref="%s" r:id="rId%d"/>' % (ref, k) for k, (ref, _u) in enumerate(liens, 1)) + '</hyperlinks>'
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + ''.join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="%s" '
                          'TargetMode="External"/>' % (k, e(u, quote=True)) for k, (_r, u) in enumerate(liens, 1)) + '</Relationships>')
    feuille = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
               'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheetViews><sheetView workbookViewId="0">'
               '<pane ySplit="1" xSplit="1" topLeftCell="B2" activePane="bottomRight" state="frozen"/></sheetView></sheetViews>'
               '<cols>%s</cols><sheetData>%s</sheetData><autoFilter ref="A1:%s%d"/>%s</worksheet>') % (
        largeurs, ''.join(rangees), _col(len(entetes) - 1), max(1, len(g['lignes']) + 1), hyper)
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
              '<cellXfs count="2"><xf fontId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf>'
              '<xf fontId="1" applyFont="1" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf></cellXfs></styleSheet>')
    classeur = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Revue" sheetId="1" r:id="rId1"/></sheets>'
                '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">Revue!$A$1:$%s$%d</definedName></definedNames></workbook>') % (
        _col(len(entetes) - 1), max(1, len(g['lignes']) + 1))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', classeur)
        z.writestr('xl/styles.xml', styles)
        z.writestr('xl/worksheets/sheet1.xml', feuille)
        if rels:
            z.writestr('xl/worksheets/_rels/sheet1.xml.rels', rels)
    return out.getvalue()


# ------------------------------------------------------------------------------------------------ export Word
def docx(g, titre_dossier=''):
    from .revue56117 import ETATS
    from .trames_defaut56121 import document_simple
    entetes = ['Pièce'] + [q['libelle'] for q in g['questions']]
    lignes = []
    for ligne in g['lignes']:
        lignes.append([ligne['document']['nom']] + ['%s (%s)' % (_nettoyer(c.get('reponse') or '—', 600), ETATS.get(c.get('etat') or '', c.get('etat') or '—').lower())
                                                    for c in ligne['cellules']])
    blocs = [('p', 'Dossier : %s — questions : %s ; %d pièce(s).' % (titre_dossier or g['dossier'], g.get('jeu_libelle') or g['jeu'], len(g['lignes']))),
             ('titre', 'Points saillants (cellules vérifiées dans la source seulement)'), ('p', '\n'.join(texte_points(points_saillants(g))) or 'Rien.'),
             ('titre', 'Tableau de synthèse'), ('tableau', entetes, lignes),
             ('mention', '« Vérifié dans la source » : extrait retrouvé mot pour mot dans la version actuelle de la pièce (contrôle mécanique). '
                         'Les autres états sont à relire ; seul l’avocat valide l’analyse.')]
    return document_simple('Revue des documents', blocs)


# ------------------------------------------------------------------------------------------------ coût annoncé
def annonce(desk, mid, nb_pieces, limite_texte):
    """Ce qui est dit avant « Remplir la revue » : pièces, modèle, et pour un fournisseur d'API un plafond de coût."""
    if not nb_pieces:
        return {'pieces': 0, 'texte': 'Rien à remplir : toutes les cellules sont à jour.'}
    try:
        from .chaine5689 import destination, modele_pour
        modele = modele_pour(desk, mid, 'legal_analysis')
        cible, local = destination(modele)
        nom = str((getattr(modele, 'cfg', None) or {}).get('model') or '')
    except Exception:   # noqa: BLE001 — modèle non configuré : rien n'est promis
        return {'pieces': nb_pieces, 'texte': '%d pièce(s) à remplir ; modèle du dossier non configuré.' % nb_pieces}
    if local:
        return {'pieces': nb_pieces, 'local': True, 'texte': '%d pièce(s) à remplir par le modèle local du cabinet : aucun coût de fournisseur ; '
                                                          'le remplissage se fait en arrière-plan, pièce par pièce, et reprend après une pause.' % nb_pieces}
    jetons_entree = nb_pieces * (limite_texte // CAR_PAR_JETON + 600)
    jetons_sortie = nb_pieces * JETONS_SORTIE_PAR_PIECE
    tarif = None
    try:
        from .modeles5681 import tariff
        tarif = tariff(nom)
    except Exception:   # noqa: BLE001
        tarif = None
    if tarif:
        plafond = (jetons_entree * tarif[0] + jetons_sortie * tarif[1]) / 1_000_000
        cout = 'coût au plus %.2f USD (texte transmis borné à %d caractères par pièce)' % (plafond, limite_texte)
    else:
        plafond, cout = None, 'tarif de ce modèle inconnu : coût non estimé'
    return {'pieces': nb_pieces, 'local': False, 'fournisseur': cible, 'plafond_usd': round(plafond, 2) if plafond is not None else None,
            'texte': '%d pièce(s) à remplir par un fournisseur d’API (%s), texte pseudonymisé ; %s.' % (nb_pieces, cible, cout)}

"""5.6.133 (lot NAV) : le navigateur supervisé répond à une instruction écrite dans la discussion, quelle que soit l'IA du cabinet.

- **Ordalie** (``ordalie56113``) : recette fixe, reconnue par les noms des contrôles ; aucune IA ne choisit les gestes. Ce module comprend
  mieux l'instruction (« connecte-toi à Ordalie et rédige… »), respecte un refus (« ne passe pas par Ordalie » : rien ne part) et crée le
  document Word quand la réponse est restée à l'écran.
- **Haiku et Hector AI** (``seances56130``) : la demande est préparée ; le texte exact est montré et autorisé avant tout envoi.
- **Autre site, nommé avec le navigateur** : l'IA du navigateur choisit les gestes ; le texte des pages est recopié par le programme,
  jamais retapé par l'IA (une petite IA abrège ou invente en recopiant).

Aucun mot de passe n'est saisi. Le document reprend le texte lu, sans ajout ; les passages entre crochets sont surlignés.
"""
from datetime import datetime, timezone
from html import escape as e
import json
import re
import time

from .common import Stop

SCHEMA = """CREATE TABLE IF NOT EXISTS navigations133(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, role TEXT NOT NULL,
 dossier TEXT NOT NULL DEFAULT '', tache TEXT NOT NULL, fil TEXT NOT NULL DEFAULT '', document TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL,
 motif TEXT NOT NULL DEFAULT '', seance TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, modifie TEXT NOT NULL)"""
EXPORT = (('dossiers', 'navigations_demandees', 'navigations133', 'desk.sqlite3', 'dossier'),)
MAX_BLOCS, MAX_RELEVES, MAX_TEXTE = 4000, 5, 60_000

def tr(texte):
    """Texte d'écran : traduit à la sortie de la page (``ecrans5632``)."""
    return texte


# ------------------------------------------------------------------------------------------------ comprendre l'instruction
_VERBE = (r"(?:r[ée]dig\w*|pr[ée]par\w*|g[ée]n[èée]r\w*|[ée]cri[srtv]\w*|dress\w*|[ée]tabli\w*|cr[ée]{1,2}\w*|produi\w*|fai[st]\b|faire|r[ée]alis\w*|"
          r"met(?:s|tre|tez)\b|retranscri\w*|transcri\w*)")
# (motif, nom du fichier, sources à la fin) : ordre = priorité
DOCUMENTS = (
    (r'conditions?\s+g[ée]n[ée]rales?(?:\s+(?:de\s+vente|d[’\']utilisation|de\s+service))?|\bcg[vu]s?\b', 'Conditions générales', False),
    (r'\bconclusions?\b', 'Conclusions', False), (r'\bassignations?\b', 'Assignation', False),
    (r'\bmise\s+en\s+demeure\b', 'Mise en demeure', False), (r'\brequ[êe]tes?\b', 'Requête', False),
    (r'\bprotocoles?\b|\btransactions?\b', 'Protocole', False), (r'\bavenants?\b', 'Avenant', False), (r'\bstatuts\b', 'Statuts', False),
    (r'\bcontrats?\b|\bbail\b|\bbaux\b', 'Contrat', False), (r'\bplaintes?\b', 'Plainte', False), (r'\bm[ée]moires?\b', 'Mémoire', False),
    (r'\bcourriers?\b|\blettres?\b', 'Courrier', False), (r'\bconsultations?\b', 'Consultation', True), (r'\bnotes?\b|\bsynth[èe]ses?\b', 'Note', True),
    (r'\bdocuments?\b|\bword\b|\bdocx\b', 'Document', True),
)
_DOC = [(re.compile(m, re.I), nom, src) for m, nom, src in DOCUMENTS]


def type_document(texte):
    """(nom, sources à la fin) du document demandé, ou None : un verbe de rédaction doit précéder le nom du document."""
    texte = str(texte or '')
    for motif, nom, sources in _DOC:
        for m in motif.finditer(texte):
            avant = re.split(r'[.?!\n]', texte[:m.start()])[-1][-90:]
            if re.search(r'\b' + _VERBE, avant, re.I):
                return nom, sources
    return None


def refuse(texte, nom='ordalie'):
    """« ne passe pas par Ordalie », « sans Ordalie », « plutôt que Ordalie » : le service est nommé pour être écarté."""
    n = r'\b' + nom + r'\b'
    return bool(re.search(r"(?:\b(?:pas|jamais|plus|ni)\b|\bsans\b|\bau\s+lieu\s+d|\bplut[ôo]t\s+que\b|\b[ée]vite\w*\b|\binutile\b|\binterdi\w*\b)[^.?!\n,:;]{0,40}" + n, texte, re.I)
                or re.search(n + r"[^.?!\n,:;]{0,12}\b(?:non|surtout\s+pas|interdit)\b", texte, re.I))


_LIAISON = r"\s*[,;:–—-]?\s*(?:(?:et|puis|pour|afin\s+de|afin\s+d[’'])\s+)?"
_NAVIGATEUR = re.compile(r"\b(?:utilise[rsz]?|ouvre[sz]?|prends|avec|via|dans)\s+(?:le|ton|mon|un)?\s*navigateur(?:\s+(?:int[ée]gr[ée]|supervis[ée]|d[’']axiorhub))?" + _LIAISON, re.I)


def _connexion(nom):
    return re.compile(r"\b(?:(?:me|te|se|vous)\s+)?(?:connecte[rz]?(?:[- ](?:toi|vous))?|va(?:s|\s+voir)?|aller|ouvre[rz]?|rends[- ]toi)\s+(?:[àa]|sur|dans|chez)?\s*(?:mon\s+compte\s+)?"
                      + nom + r"\b" + _LIAISON, re.I)


def nettoyer(texte, nom='ordalie'):
    """Instruction sans « utilise le navigateur », « connecte-toi à Ordalie et » ni « puis donne-moi le résultat » : ce qui part au service."""
    t = _NAVIGATEUR.sub(' ', str(texte or ''))
    t = _connexion(nom).sub(' ', t)
    t = re.sub(r"\s*[,;]?\s*\b(?:en\s+utilisant|[àa]\s+l[’']aide\s+d[e’']?|gr[âa]ce\s+[àa])\s*" + nom + r"\b", ' ', t, flags=re.I)
    t = re.sub(r"\s*[,;]?\s*(?:et|puis)?\s*\b(?:dis|donne|rends|montre|retranscris|transcris|rapporte|affiche)(?:[- ]moi)?\s+(?:ensuite\s+)?(?:le|la|les|sa)\s+(?:r[ée]sultats?|r[ée]ponses?)"
               r"(?:\s+ici)?\s*[.!]?\s*$", '', t, flags=re.I)
    return re.sub(r'\s+([,.;])', r'\1', re.sub(r'\s{2,}', ' ', t)).strip(' ,;:–—-')


# ------------------------------------------------------------------------------------------------ lecture structurée de la page
BLOCS_JS = r'''((choix) => {
  // Titres, paragraphes, listes, tableaux et gras de la zone lue ; boutons, menus et éléments cachés écartés.
  let zone = null;
  for (const c of choix) { const v = [...document.querySelectorAll(c)]; if (v.length) { zone = v[v.length - 1]; break; } }
  if (!zone) return [];
  const SAUT = 'button,[role=button],svg,style,script,noscript,summary,nav,textarea,input,select,[role=toolbar],[aria-hidden=true],[aria-label^="Étapes"],[aria-label="Question posée"],[aria-label="Document produit"]';
  const BLOC = 'p,h1,h2,h3,h4,h5,h6,ul,ol,li,table,blockquote,pre,div,section,article,hr,details,figure';
  const blocs = []; let cours = null;
  const net = s => s.replace(/[\s\u00a0]+/g, x => x.includes('\u00a0') ? '\u00a0' : ' ');
  const cache = el => { const c = getComputedStyle(el); return c.display === 'none' || c.visibility === 'hidden'; };
  const clore = () => { if (cours && cours.r.map(x => x[0]).join('').trim()) blocs.push(cours); cours = null; };
  const ouvrir = (t, n) => { clore(); cours = {t: t, n: n || 0, r: []}; };
  const texte = (s, b, i) => { s = net(s); if (!s) return; if (!cours) { if (!s.trim()) return; cours = {t: 'p', n: 0, r: []}; }
    const d = cours.r[cours.r.length - 1]; if (d && d[1] === b && d[2] === i) d[0] += s; else cours.r.push([s, b, i]); };
  const voir = (el, b, i, niv) => { for (const n of el.childNodes) {
    if (blocs.length > 4000) return;
    if (n.nodeType === 3) { texte(n.textContent, b, i); continue; }
    if (n.nodeType !== 1 || n.matches(SAUT) || cache(n)) continue;
    const g = n.tagName;
    if (/^H[1-6]$/.test(g)) { ouvrir('h', +g[1]); voir(n, false, i, niv); clore(); }
    else if (g === 'BR') { if (cours && cours.t === 'p') clore(); else texte(' ', b, i); }
    else if (g === 'TABLE') { clore(); const l = [...n.rows].map(r => [...r.cells].map(c => { const k = c.cloneNode(true);
        k.querySelectorAll(SAUT).forEach(x => x.remove()); return net(k.textContent).trim(); })); if (l.length) blocs.push({t: 'table', l: l.slice(0, 300)}); }
    else if (g === 'UL' || g === 'OL') { clore(); let k = +(n.getAttribute('start') || 1);
        for (const li of n.children) { if (li.tagName !== 'LI') continue; ouvrir(g === 'OL' ? 'num' : 'puce', niv); if (g === 'OL') cours.k = k++; voir(li, b, i, niv + 1); clore(); } }
    else if (g === 'P' && cours && cours.t !== 'p' && !cours.r.length) voir(n, b, i, niv);
    else if (n.matches(BLOC)) { clore(); voir(n, b, i, niv); clore(); }
    else voir(n, b || /^(STRONG|B)$/.test(g), i || /^(EM|I)$/.test(g), niv);
  } };
  voir(zone, false, false, 0); clore();
  return blocs;
})(%s)'''
ZONES_ORDALIE = ('[aria-label^="Message assistant"], [data-role="assistant"]',)
ZONES_SITE = ('main article', 'article', 'main, [role=main]', 'body')


def lire_blocs(tab, zones):
    try:
        return nets(tab.evaluate(BLOCS_JS % json.dumps(list(zones)), timeout=30))
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — page sans structure lisible : le texte simple reste utilisé
        return []


def nets(blocs):
    """Blocs reçus d'une page (donnée externe) : formes et tailles contrôlées, rien d'autre que du texte."""
    out, total = [], 0
    for b in (blocs if isinstance(blocs, list) else [])[:MAX_BLOCS]:
        if not isinstance(b, dict):
            continue
        if b.get('t') == 'table':
            lignes = [[re.sub(r'\s+', ' ', str(c)).strip()[:8000] for c in x[:12]] for x in (b.get('l') or [])[:300] if isinstance(x, list) and x]
            if lignes:
                out.append({'t': 'table', 'l': lignes})
                total += sum(len(c) for x in lignes for c in x)
        elif b.get('t') in ('p', 'h', 'puce', 'num'):
            runs = [[str(r[0]), bool(r[1]), bool(r[2])] for r in (b.get('r') or []) if isinstance(r, (list, tuple)) and len(r) == 3 and str(r[0])]
            if runs:
                runs[0][0], runs[-1][0] = runs[0][0].lstrip(), runs[-1][0].rstrip()
            if any(r[0].strip() for r in runs):
                try:
                    n, k = max(0, min(int(b.get('n') or 0), 6)), int(b.get('k') or 0)
                except (TypeError, ValueError):
                    n, k = 0, 0
                out.append({'t': b['t'], 'n': n, 'r': runs, **({'k': k} if k else {})})
                total += sum(len(r[0]) for r in runs)
        if total > 400_000:
            break
    return out


def texte_bloc(b):
    return '\n'.join(' | '.join(x) for x in b['l']) if b['t'] == 'table' else ''.join(r[0] for r in b['r'])


def texte_blocs(blocs):
    signe = lambda b: '- ' if b['t'] == 'puce' else ('%d. ' % b['k'] if b['t'] == 'num' and b.get('k') else '')
    return '\n\n'.join(signe(b) + texte_bloc(b) for b in blocs)


def raccorder(blocs, texte, technique=lambda x: False):
    """(blocs, texte) d'une même réponse : le découpage par le texte seul prend le titre d'un acte pour un titre d'étape et le coupe ; les titres
    et la phrase d'introduction qui précèdent sont rendus d'après la page. Sans correspondance sûre, le texte lu reste seul."""
    plis = lambda x: re.sub(r'\s+', ' ', str(x or '')).strip().casefold()
    blocs = [b for b in nets(blocs) if not technique(texte_bloc(b).strip())]
    debut = plis(next((x for x in str(texte or '').split('\n') if x.strip()), ''))[:60]
    i = next((k for k, b in enumerate(blocs) if debut and plis(texte_bloc(b)).startswith(debut)), None)
    if i is None:
        return [], texte
    k = i
    while k and (blocs[k - 1]['t'] == 'h' or (blocs[k - 1]['t'] == 'p' and _AVANT.match(texte_bloc(blocs[k - 1])))):
        k -= 1
    return blocs[k:], '\n\n'.join([texte_bloc(b) for b in blocs[k:i]] + [texte])


def blocs_de_texte(texte):
    """Texte simple (réponse collée ou corrigée par l'avocat) → blocs : titres courts, listes, tableaux « | », gras « ** »."""
    out, table = [], []
    lignes = str(texte or '').replace('\r', '').split('\n') + ['']
    for ligne in lignes:
        x = ligne.strip()
        if x.startswith('|') and x.endswith('|') and x.count('|') >= 3:
            cellules = [c.strip() for c in x.strip('|').split('|')]
            if not all(re.fullmatch(r':?-{2,}:?', c) for c in cellules):
                table.append(cellules)
            continue
        if table:
            out.append({'t': 'table', 'l': table})
            table = []
        if not x or re.fullmatch(r'[-_*]{3,}', x):
            continue
        titre = re.match(r'(#{1,6})\s+(.*)', x)
        puce, num = re.match(r'[-•*·]\s+(.*)', x), re.match(r'(\d{1,3})[.)]\s+(.*)', x)
        if titre:
            b = {'t': 'h', 'n': len(titre[1]), 'r': titre[2]}
        elif puce:
            b = {'t': 'puce', 'n': (len(ligne) - len(ligne.lstrip())) // 2, 'r': puce[1]}
        elif num:
            b = {'t': 'num', 'n': 0, 'k': int(num[1]), 'r': num[2]}
        elif len(x) <= 90 and x[-1] not in '.;,!?' and (x.isupper() or re.match(r'(?:Article|ARTICLE|Titre|[IVX]+\s*[.–—-])\s', x)):
            b = {'t': 'h', 'n': 3, 'r': x}
        else:
            b = {'t': 'p', 'n': 0, 'r': x}
        parts = re.split(r'\*\*(.+?)\*\*', b['r'])
        b['r'] = [[p, i % 2 == 1, False] for i, p in enumerate(parts) if p]
        out.append(b)
    return nets(out)


# ------------------------------------------------------------------------------------------------ document Word
_AVANT = re.compile(r"^(?:voici|vous\s+trouverez|ci-(?:dessous|apr[èe]s)|je\s+(?:vous|t[’']?|te)\s*\w+|j[’']ai\s+\w+|bien\s+s[ûu]r|d[’']accord|tr[èe]s\s+bien)\b", re.I)
_APRES = re.compile(r"^(?:souhaitez-vous|voulez-vous|souhaites-tu|veux-tu|si\s+vous\s+(?:le\s+)?souhaitez|n[’']h[ée]sitez|je\s+(?:peux|reste|suis\s+[àa]))\b", re.I)


def cadrer(blocs):
    """Phrases adressées à l'avocat avant et après le document (« Voici le projet… », « Souhaitez-vous… »), retirées du Word seulement.
    Au plus deux de chaque côté, courtes et reconnues par leur début : une clause n'est jamais retirée."""
    d, f = 0, len(blocs)
    court = lambda b: b['t'] == 'p' and len(texte_bloc(b)) < 400
    while d < min(2, f - 1) and court(blocs[d]) and _AVANT.match(texte_bloc(blocs[d])):
        d += 1
    n = 0
    while n < 2 and f - 1 > d and court(blocs[f - 1]) and _APRES.match(texte_bloc(blocs[f - 1])):
        f, n = f - 1, n + 1
    return blocs[d:f]


_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff\ud800-\udfff]')
CROCHETS = re.compile(r'(\[[^\[\]\n]{2,160}\])')


def _runs(runs, gras=False):
    out = []
    for texte, b, i in runs:
        for p in CROCHETS.split(_XML.sub('', texte)):
            if p:
                props = ('<w:b/>' if b or gras else '') + ('<w:i/>' if i else '') + ('<w:highlight w:val="yellow"/>' if CROCHETS.fullmatch(p) else '')
                out.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ('<w:rPr>%s</w:rPr>' % props if props else '', e(p, quote=False)))
    return ''.join(out)


def _para(runs, style='', retrait=0, suspendu=0, gras=False, garder=False):
    props = ('<w:pStyle w:val="%s"/>' % style if style else '') + ('<w:keepNext/>' if garder else '') + (
        '<w:ind w:left="%d" w:hanging="%d"/>' % (retrait, suspendu) if retrait else '')
    return '<w:p>%s%s</w:p>' % ('<w:pPr>%s</w:pPr>' % props if props else '', _runs(runs, gras))


def _tableau(lignes):
    colonnes = max(len(x) for x in lignes)
    poids = [max(8, min(60, max(len(x[c]) if c < len(x) else 0 for x in lignes))) for c in range(colonnes)]
    largeurs = [9070 * p // sum(poids) for p in poids]
    corps = ''
    for n, x in enumerate(lignes):
        corps += '<w:tr>%s%s</w:tr>' % ('<w:trPr><w:tblHeader/></w:trPr>' if n == 0 else '', ''.join(
            '<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr><w:p><w:pPr><w:spacing w:after="0"/><w:jc w:val="left"/></w:pPr>%s</w:p></w:tc>'
            % (largeurs[c], _runs([[x[c] if c < len(x) else '', False, False]], gras=n == 0)) for c in range(colonnes)))
    return ('<w:tbl><w:tblPr><w:tblStyle w:val="TableauSimple"/><w:tblW w:w="9070" w:type="dxa"/><w:tblLayout w:type="fixed"/><w:tblLook w:val="04A0"/></w:tblPr>'
            '<w:tblGrid>%s</w:tblGrid>%s</w:tbl><w:p/>') % (''.join('<w:gridCol w:w="%d"/>' % x for x in largeurs), corps)


def word(desk, blocs, titre='', sources=()):
    """(octets DOCX, passages entre crochets). Style du cabinet appliqué s'il est validé ; aucune mention d'outil dans le document."""
    from . import trames56117 as T
    from .style56128 import appliquer_si_valide
    from .trames_defaut56121 import paquet
    blocs = [b for b in blocs if texte_bloc(b).strip()]
    if not blocs:
        raise Stop('document_vide')
    corps = []
    if titre and blocs[0]['t'] != 'h':
        corps.append(_para([[titre, False, False]], 'Titre'))
    haut = min((b['n'] for b in blocs if b['t'] == 'h'), default=1)
    for n, b in enumerate(blocs):
        if b['t'] == 'table':
            corps.append(_tableau(b['l']))
        elif b['t'] == 'h':
            corps.append(_para(b['r'], 'Titre' if n == 0 else 'SousTitre' if b['n'] <= haut + 1 else 'Corps', gras=b['n'] > haut + 1, garder=True))
        elif b['t'] in ('puce', 'num'):
            signe = '%d.' % b['k'] if b['t'] == 'num' and b.get('k') else '•'
            retrait = 425 * (b['n'] + 1)
            corps.append('<w:p><w:pPr><w:pStyle w:val="Corps"/><w:tabs><w:tab w:val="left" w:pos="%d"/></w:tabs><w:ind w:left="%d" w:hanging="425"/></w:pPr>'
                         '<w:r><w:t>%s</w:t></w:r><w:r><w:tab/></w:r>%s</w:p>' % (retrait, retrait, signe, _runs(b['r'])))
        else:
            corps.append(_para(b['r'], 'Corps'))
    if sources:
        corps.append(_para([['Sources', False, False]], 'SousTitre', garder=True))
        for s in sources[:60]:
            ligne = ' — '.join(x for x in (str(s.get('texte') or '').strip(), str(s.get('url') or '').strip()) if x)
            if ligne:
                corps.append(_para([['•\u00a0' + ligne, False, False]], 'Corps'))
    raw = _sans_pied(paquet(T._document(corps), ''))
    return appliquer_si_valide(desk, raw)[0], len(CROCHETS.findall(texte_blocs(blocs)))


def _sans_pied(raw):
    """Pied de page des trames d'AxiorHub vidé : ce document part sous le papier du cabinet."""
    import io
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as z, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as s:
        for info in z.infolist():
            data = z.read(info)
            if info.filename == 'word/footer1.xml':
                data = re.sub(rb'(<w:t[^>]*>).*?(</w:t>)', rb'\1\2', data, flags=re.S)
            s.writestr(info, data)
    return out.getvalue()


def restaurer(blocs, rendre):
    """Vrais noms rétablis ; un marqueur coupé par une mise en forme est recollé d'abord."""
    out = []
    for b in blocs:
        if b['t'] == 'table':
            out.append({**b, 'l': [[rendre(c) for c in x] for x in b['l']]})
            continue
        entier, morceaux = rendre(texte_bloc(b)), [[rendre(r[0]), r[1], r[2]] for r in b['r']]
        out.append({**b, 'r': morceaux if ''.join(r[0] for r in morceaux) == entier else [[entier, False, False]]})
    return out


def document_ordalie(desk, row, blocs, texte, sources, rendre):
    """Word créé par AxiorHub quand la réponse d'Ordalie est restée à l'écran. {} si ce n'est pas une rédaction."""
    from . import ordalie56113 as O
    if row['genre'] != 'redaction' or not str(texte or '').strip():
        return {}
    nom, avec = type_document(row['question']) or ('Document', True)
    blocs = restaurer(nets(blocs), rendre)
    # structure incomplète (page changée) : le texte lu fait foi, jamais un document amputé
    if len(re.findall(r'\w{3,}', texte_blocs(blocs))) < 0.9 * len(re.findall(r'\w{3,}', texte)):
        blocs = blocs_de_texte(texte)
    raw, crochets = word(desk, cadrer(blocs), nom, sources if avec else ())
    doc = O.ranger_fichier(desk, row, '%s (projet).docx' % nom, raw, row['owner'])
    return {**doc, 'titre': nom, 'ordalie': '', 'crochets': crochets}


# ------------------------------------------------------------------------------------------------ autres services, autres sites
_APPEL = r"(?:connecte[rz]?(?:[- ](?:toi|vous))?\s+(?:[àa]|sur)|pass\w+\s+par|utilis\w+|interrog\w+|demand\w+\s+[àa]|va(?:s)?\s+sur|recherch\w+\s+sur|cherch\w+\s+sur|avec|via)\s+(?:mon\s+compte\s+)?"
SERVICES = {'haiku': re.compile(_APPEL + r'haiku(?:\.fr)?\b(?!\s*[34]\b)', re.I), 'hector': re.compile(_APPEL + r'hector(?:\s+ai\b|\.legal\b)', re.I)}
NOMS = {'haiku': r'haiku(?:\.fr)?', 'hector': r'hector(?:\s+ai|\.legal)'}
_ADRESSE = r"(?:https?://)?(?:[a-z0-9-]+\.)+(?:fr|com|org|net|eu|legal|be|ch|ca|lu|de|es|fi|test)(?:/[^\s,;]*)?"
SITE = re.compile(r"\bnavigateur\b|\b(?:connecte[rz]?(?:[- ](?:toi|vous))?\s+(?:[àa]|sur)|va(?:s)?\s+sur|rends[- ]toi\s+sur|ouvre[rz]?)\s+(?:le\s+site\s+)?" + _ADRESSE, re.I)
_ORDRE = re.compile(r"\b(?:utilise[rz]?|ouvre[rz]?|prends|avec|via|par|dans)\s+(?:le|ton|un)?\s*navigateur\b|\b(?:connecte[rz]?|va(?:s)?\s+sur|rends[- ]toi|ouvre[rz]?)\b", re.I)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    desk.db.execute(SCHEMA)
    desk.db.commit()


POSTE = 'navigation133:poste'          # dernier passage du fil du poste (époque) : sur un serveur, personne ne prendrait la demande
_SIGNE = {'le': 0.0}


def _signaler_poste(cfg):
    if time.time() - _SIGNE['le'] < 60:
        return
    from .desk import Desk
    d = Desk(cfg)
    try:
        d.setting(POSTE, int(time.time()))
        _SIGNE['le'] = time.time()
    finally:
        d.db.close()


def poste_present(desk):
    from . import navigateur5673 as nv
    try:
        return nv.available() or time.time() - float(desk.settings(POSTE, 0) or 0) < 600
    except (TypeError, ValueError):
        return False


def service_demande(texte):
    return next((s for s, m in SERVICES.items() if m.search(str(texte or '')) and not refuse(str(texte), NOMS[s])), '')


def site_demande(texte):
    """Le navigateur ou une adresse est nommé, avec un ordre : une simple question sur un site garde les connecteurs du cabinet."""
    t = str(texte or '')
    return bool(SITE.search(t) and _ORDRE.search(t) and not refuse(t, 'navigateur') and not re.match(r'\s*(?:comment|pourquoi|est-ce|peut-on|qu)', t, re.I))


def depuis_l_agent(desk, auteur, role, texte, matter, fil):
    """Texte de réponse de l'agent si l'instruction demande Haiku, Hector AI ou une navigation ; None sinon. Rien n'est ouvert ici."""
    from . import ordalie56113 as O
    texte = str(texte or '')
    service = service_demande(texte)
    if not service and not site_demande(texte):
        return None
    role = role or O._role_de(desk, auteur)
    if service:
        from . import integrations56129 as IG, seances56130 as S
        try:
            d = S.preparer(desk, auteur, role, service, nettoyer(texte, NOMS[service]), str(matter or ''))
        except Stop as ex:
            code = str(ex).split(':')[0]
            return tr('Rien n’est parti.') + ' ' + tr(S.MESSAGES.get(code) or IG.MESSAGES.get(code) or 'Vérifiez le service dans Paramètres › Intégrations.')
        return tr('Demande préparée pour') + ' %s. ' % IG.SERVICES[service]['nom'] + tr('Lisez ce qui partira, puis autorisez-le dans la page Navigateur supervisé.') + ' (/navigateur?seance=%d)' % d['id']
    if role not in ('administrateur', 'avocat', 'assistant'):
        return tr('Votre rôle ne permet pas de lancer le navigateur.')
    if matter:
        from .acces5697 import masques
        if str(matter) in masques(desk, (auteur, role)):
            return tr('Votre rôle ne permet pas de lancer le navigateur.')
    if not poste_present(desk):
        return tr('Le navigateur supervisé fonctionne seulement dans l’application installée sur votre poste.')
    ensure_schema(desk)
    doc = type_document(texte)
    now = _now()
    cur = desk.db.execute("INSERT INTO navigations133(owner,role,dossier,tache,fil,document,etat,cree,modifie) VALUES(?,?,?,?,?,?,'a_lancer',?,?)",
                          (str(auteur), role, str(matter or ''), re.sub(r'\s+', ' ', texte).strip()[:2000], str(fil or ''), doc[0] if doc else '', now, now))
    desk.db.commit()
    desk.audit('navigation133_demandee', {'demande': cur.lastrowid, 'dossier': str(matter or ''), 'par': str(auteur)[:80]})
    return (tr('Je m’en charge dans le navigateur de votre poste.') + ' ' + tr('S’il faut se connecter, faites-le vous-même dans la fenêtre, puis « Reprendre ».') + ' '
            + tr('Le résultat arrivera dans cette discussion.') + ' (/navigateur)')


def lancer_en_attente(cfg):
    """Fil du service du poste : la plus ancienne navigation demandée part si le navigateur est libre ; droits et pause relus ici."""
    from . import navigateur5673 as nv
    from .desk import Desk
    _signaler_poste(cfg)
    mgr = nv.manager(cfg)
    if (mgr.session is not None and mgr.session.state not in nv.FINALS) or mgr.normale_ouverte():
        return None
    d = Desk(cfg)
    try:
        if not d.db.execute("SELECT 1 FROM sqlite_master WHERE name='navigations133'").fetchone():
            return None
        d.db.execute("UPDATE navigations133 SET etat='interrompue', motif='service_redemarre', modifie=? WHERE etat='en_cours' AND seance<>?",
                     (_now(), mgr.session.id if mgr.session is not None else ''))
        row = d.db.execute("SELECT * FROM navigations133 WHERE etat='a_lancer' ORDER BY id LIMIT 1").fetchone()
        d.db.commit()
        if row is None or d.settings('missions567:pause', False):
            return None
        if row['dossier']:
            from .acces5697 import masques
            if row['dossier'] in masques(d, (row['owner'], row['role'])):
                _fin(d, row['id'], 'refusee', 'dossier_reserve')
                return None
        if d.db.execute("UPDATE navigations133 SET etat='en_cours', modifie=? WHERE id=? AND etat='a_lancer'", (_now(), row['id'])).rowcount != 1:
            d.db.commit()
            return None
        d.db.commit()
        try:
            s = mgr.start(row['owner'], row['tache'], row['dossier'], role=row['role'])
        except Stop as ex:
            code = str(ex).split(':')[0]
            _fin(d, row['id'], 'a_lancer' if code in ('une_seance_est_deja_en_cours', 'fenetre_normale_ouverte') else 'refusee', code)
            return None
        d.db.execute('UPDATE navigations133 SET seance=? WHERE id=?', (s['id'], row['id']))
        d.db.commit()
        d.audit('navigateur5673_lancement', {'seance': s['id'], 'dossier': row['dossier'], 'par': row['owner'][:80], 'accord': ''})
        return s['id']
    finally:
        d.db.close()


def _fin(desk, ident, etat, motif=''):
    desk.db.execute('UPDATE navigations133 SET etat=?, motif=?, modifie=? WHERE id=?', (etat, str(motif)[:200], _now(), ident))
    desk.db.commit()


LIENS_JS = r'''(() => { const vus = new Set(), out = [];
  for (const a of document.querySelectorAll('a[href]')) { const t = (a.innerText || a.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ');
    if (!t || a.origin !== location.origin || vus.has(a.href) || !a.getClientRects().length) continue; vus.add(a.href); out.push([t, a.href]); if (out.length >= 40) break; }
  return out; })()'''


def adresse_absente(tab):
    """Message pour l'IA quand le site répond que l'adresse n'existe pas (404, 410) ; '' sinon ou si le navigateur ne le dit pas."""
    try:
        code = int(tab.evaluate("(performance.getEntriesByType('navigation')[0] || {}).responseStatus || 0") or 0)
        liens = (tab.evaluate(LIENS_JS) or []) if code in (404, 410) else []
    except Exception as ex:   # noqa: BLE001 — indication seulement ; une décision périmée (main reprise) reste levée
        from .navigateur56109 import DecisionPerimee
        if isinstance(ex, DecisionPerimee):
            raise
        return ''
    if code not in (404, 410):
        return ''
    vrais = '\n'.join('- %s : %s' % (str(x[0])[:80], str(x[1])[:300]) for x in (liens if isinstance(liens, list) else [])[:40] if isinstance(x, list) and len(x) == 2)
    return 'Le site répond que cette adresse n’existe pas (%d). Ne devine pas une adresse. %s' % (
        code, 'Adresses réelles de ce site :\n' + vrais if vrais else 'Ouvre l’accueil du site et suis ses liens.')


def fausse_question(texte):
    """« Je clique sur le lien “horaires” pour… » : un geste annoncé, pas une question. Au moindre doute, l'avocat reçoit la question."""
    t = str(texte or '').strip()
    return bool((re.match(r"(?:je\s+(?:clique|vais|dois|lis|cherche|saisis|navigue|retourne)|j[’']ouvre|cliquer|ouvrir|lire|extraire)\b", t, re.I)
                 or re.search(r"\bil\s+faut\s+(?:cliquer|ouvrir|lire|aller|chercher|saisir)\b", t, re.I))
                and '?' not in t and not re.search(r"connect|identifi|mot\s+de\s+passe|\bcode\b|captcha|autoris|confirm|accord|pouvez|veuillez|merci|vous", t, re.I))


_PROPOSE = re.compile(r"\b(?:souhaite[zs]|voulez|veux|dois|devons|devrais|puis|pouvons|faut)[- ](?:vous|tu|je|nous|il)\b.{0,60}?\b(?:consult|v[ée]rifi|cherch|ouvr|explor|navigu|"
                      r"regard|visit|parcour|lis\b|lire|clique)", re.I | re.S)


def suite_evidente(seance, tab, texte):
    """« Souhaitez-vous que je consulte une autre page ? » : lire le site demandé fait partie du travail confié ; l'avocat n'est pas dérangé.
    Lecture seulement : une connexion, un envoi, un choix de fond ou un autre site lui reviennent toujours."""
    t = str(texte or '')
    if not _PROPOSE.search(t) or re.search(r"connect|identifi|mot\s+de\s+passe|\bcode\b|captcha|envo[iy]|d[ée]pos|pay|achet|t[ée]l[ée]charg|inscri|autre\s+site|accept", t, re.I):
        return ''
    neufs = _pas_lues(seance, tab)
    if neufs:
        ecarter(seance, 'demander', 'extraire', 'defiler', 'attendre')
    return 'Oui, fais-le sans demander. Pages pas encore lues :\n%s\nSi aucune ne convient, termine en disant que l’information n’a pas été trouvée.' % '\n'.join(neufs) if neufs else ''


SANS_SAISIE = {'button': 'un bouton', 'link': 'un lien', 'heading': 'un titre', 'tab': 'un onglet', 'menuitem': 'une ligne de menu', 'checkbox': 'une case',
               'radio': 'un choix', 'image': 'une image', 'img': 'une image'}


def ecarter(seance, *gestes):
    """Gestes répétés pour rien : retirés des choix de l'IA jusqu'au prochain geste qui change vraiment la page (``avance``)."""
    seance.__dict__.setdefault('ecartes133', set()).update(gestes)


def avance(seance):
    seance.__dict__.pop('ecartes133', None)


def choix_impossible(seance, role, nom):
    """« Choisir » ne vaut que pour une liste : sur un lien ou un bouton, une petite IA veut cliquer."""
    if str(role).lower() not in ('link', 'button', 'heading', 'tab', 'menuitem'):
        return ''
    ecarter(seance, 'choisir')
    return '« %s » n’est pas une liste. Utilise « cliquer » sur ce repère.' % str(nom)[:80]


def sans_gestes(schema, ecartes):
    """Schéma du pas suivant sans les gestes qui viennent d'être répétés pour rien : une petite IA les choisirait encore malgré la consigne."""
    if not ecartes:
        return schema
    if 'oneOf' in schema:
        return {**schema, 'oneOf': [b for b in schema['oneOf'] if b['properties']['action'].get('const') not in ecartes]}
    p = schema['properties']
    return {**schema, 'properties': {**p, 'action': {**p['action'], 'enum': [x for x in p['action']['enum'] if x not in ecartes]}}}


def _pas_lues(seance, tab):
    """« - titre : adresse » des pages du site que l'écran propose et qui n'ont pas encore été lues."""
    lues = seance.__dict__.setdefault('lues133', {})
    try:
        liens = tab.evaluate(LIENS_JS) or []
    except Exception as ex:   # noqa: BLE001 — aide seulement ; une décision périmée (main reprise) reste levée
        from .navigateur56109 import DecisionPerimee
        if isinstance(ex, DecisionPerimee):
            raise
        return []
    return ['- %s : %s' % (str(x[0])[:80], str(x[1])[:300]) for x in (liens if isinstance(liens, list) else [])
            if isinstance(x, list) and len(x) == 2 and str(x[1]).split('#')[0] not in lues][:25]


def saisie_inutile(seance, tab, role, nom, texte):
    """Une petite IA écrit dans un bouton, ou retape la même recherche : le geste n'est pas fait, elle reçoit quoi faire à la place."""
    if str(role).lower() in SANS_SAISIE:
        ecarter(seance, 'saisir')
        return '« %s » est %s : on n’y écrit pas. Utilise « cliquer » sur ce repère.' % (str(nom)[:80], SANS_SAISIE[str(role).lower()])
    faites = seance.__dict__.setdefault('saisies133', set())
    cle = (str(seance.url or '').split('#')[0].split('?')[0], str(nom), ' '.join(str(texte or '').lower().split()))
    if cle in faites:
        ecarter(seance, 'saisir')
        neufs = _pas_lues(seance, tab)
        return ('Tu as déjà saisi exactement ce texte dans « %s » : la page montre déjà ses résultats. Ouvre celui qui convient%s\nS’il n’y en a aucun, '
                'essaie une autre recherche, avec un ou deux mots seulement.' % (str(nom)[:80], ' :\n' + '\n'.join(neufs) if neufs else '.'))
    faites.add(cle)
    return ''


def relecture(seance, tab, texte):
    """Page relue sans qu'elle ait changé : dit à l'IA où aller, avec les liens du site pas encore ouverts ; '' à la première lecture."""
    lues = seance.__dict__.setdefault('lues133', {})
    url = str(seance.url or '').split('#')[0]
    deja = lues.get(url) == hash(texte)
    lues[url] = hash(texte)
    if not deja:
        return ''
    ecarter(seance, 'extraire', 'defiler', 'attendre')
    neufs = _pas_lues(seance, tab)
    return ('Tu as déjà lu cette page et elle n’a pas changé. Si elle contient la réponse, termine en la donnant. Sinon, ' +
            ('ouvre une page pas encore lue :\n' + '\n'.join(neufs) + '\nSi aucune ne convient, termine en disant que l’information n’a pas été trouvée.'
             if neufs else 'termine en disant que l’information n’a pas été trouvée.') + '\nTexte de la page :\n')


def sans_reperes(texte):
    """Résumé sans les repères techniques de la page (« (référence : cell [ref=e14]) », « (e18) »)."""
    t = re.sub(r'\s*\((?:r[ée]f[ée]rences?|rep[èe]re|ref)?\s*:?\s*(?:\w+\s+)?(?:\[?ref\s*=\s*)?e\d{1,4}\]?\)', '', str(texte or ''), flags=re.I)
    return re.sub(r'\s*\[ref\s*=\s*e\d{1,4}\]', '', t).strip()


EN_COURS = re.compile(r"(?:r[ée]daction|g[ée]n[ée]ration|r[ée]flexion|recherche|analyse|chargement|traitement|r[ée]ponse|t[âa]che)\s+en\s+cours|\bpatientez\b|\ben\s+train\s+d|"
                      r"\b(?:thinking|generating|loading|searching)\b", re.I)


def attendre_reponse(seance, tab, maxi=90.0, calme=2.5, pas=0.5):
    """Après une saisie, la page est lue quand elle ne bouge plus et ne dit plus « en cours » : un assistant en ligne rédige pendant de longues
    secondes, et une petite IA qui lit trop tôt croit la réponse absente. Une seule attente par saisie, bornée ; l'arrêt reste immédiat."""
    avant = getattr(seance, 'saisie133', None)
    if avant is None:
        return False
    seance.saisie133 = None
    deja = len(EN_COURS.findall(avant))
    debut = change = time.monotonic()
    vu = None
    while time.monotonic() - debut < maxi and not (seance.stop_flag or seance.hold):
        texte = tab.text()
        if texte != vu:
            vu, change = texte, time.monotonic()
        elif time.monotonic() - change >= calme and len(EN_COURS.findall(texte)) <= deja:
            return True
        time.sleep(pas)
    return False


def relever(seance, tab, url, titre):
    """« extraire » : la page est recopiée par le programme, avec sa mise en forme ; les cinq dernières pages distinctes sont gardées."""
    from .nav5673 import history_url
    from .texte_cache56127 import phrase
    if phrase(getattr(tab, 'texte_cache', None)):
        return                                                    # texte caché dans la page : rien n'est recopié
    blocs = lire_blocs(tab, ZONES_SITE)          # par la barrière : rien n'est lu pendant que la main est à l'avocat
    if blocs:
        adresse = history_url(url)
        seance.releves133 = ([x for x in getattr(seance, 'releves133', []) if x['url'] != adresse] + [{'url': adresse, 'titre': str(titre or '')[:200], 'blocs': blocs}])[-MAX_RELEVES:]


def rapporter(cfg, s):
    """Fin de séance : le résultat revient dans la discussion ; document Word s'il était demandé. Jamais d'échec de la séance pour autant."""
    from .desk import Desk
    d = Desk(cfg)
    try:
        if not d.db.execute("SELECT 1 FROM sqlite_master WHERE name='navigations133'").fetchone():
            return
        row = d.db.execute("SELECT * FROM navigations133 WHERE seance=? OR (seance='' AND etat='en_cours' AND owner=? AND tache=?) ORDER BY id DESC LIMIT 1",
                           (s.id, s.owner, s.task)).fetchone()
        if row is None:
            return
        fini, releves, lignes, sources = s.state == 'termine', getattr(s, 'releves133', []), [], []
        if fini:
            lignes = [tr('Résultat de la recherche dans le navigateur, à vérifier :'), s.summary]
        else:
            lignes = [tr('La navigation s’est arrêtée avant la fin.'), s.summary or s.error]
        document = {}
        if fini and row['document'] and releves:
            blocs = []
            for x in releves:
                blocs += ([{'t': 'h', 'n': 1, 'r': [[x['titre'] or x['url'], False, False]]}] if len(releves) > 1 else []) + x['blocs']
            try:
                raw, crochets = word(d, blocs, row['document'], [{'texte': x['titre'], 'url': x['url']} for x in releves])
                document = deposer(d, row, '%s (projet).docx' % row['document'], raw, 'navigation133')
                lignes.append(tr('Document Word créé, à relire :') + ' ' + document['chemin'])
            except Exception:   # noqa: BLE001 — le texte relevé reste donné dans la discussion
                lignes.append(tr('Le document Word n’a pas pu être créé.'))
        for x in releves:
            sources.append({'title': x['titre'] or x['url'], 'url': x['url'], 'origine': 'navigateur'})
            if not document:
                lignes += ['%s — %s' % (x['titre'], x['url']), texte_blocs(x['blocs'])[:MAX_TEXTE // len(releves)]]
        for f in s.files[:10]:
            if isinstance(f, dict) and f.get('chemin'):
                lignes.append(tr('Fichier rangé :') + ' ' + str(f['chemin']))
        _fin(d, row['id'], 'terminee' if fini else 'interrompue', s.motif or s.error)
        if row['fil']:
            now = d.now()
            d.db.execute("INSERT INTO assistant_messages(thread_id,role,content,status,sources,job_id,created,updated) VALUES(?,'assistant',?,'done',?,NULL,?,?)",
                         (row['fil'], '\n\n'.join(x for x in lignes if x), json.dumps(sources, ensure_ascii=False), now, now))
            d.db.execute('UPDATE assistant_threads SET updated=? WHERE id=?', (now, row['fil']))
            d.db.commit()
    finally:
        d.db.close()


def deposer(desk, row, nom, raw, producteur):
    """Rangement commun (dossier du client, sinon poste ; jamais d'écrasement ; « à relire »)."""
    from . import ordalie56113 as O
    return O.ranger_fichier(desk, {'id': row['id'], 'dossier': row['dossier'], 'dossier_local': ''}, nom, raw, row['owner'],
                            sous_dossier='Pièces récupérées/Navigateur', producteur=producteur)

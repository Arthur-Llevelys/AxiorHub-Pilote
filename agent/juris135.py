"""5.6.135 : chercher un arrêt par sa question, sur le poste, dans la copie officielle des décisions (``jurisprudence56128``, données ouvertes de la DILA).

- **Ce qui est cherché** : les titres et le sommaire écrits par la Cour, et les articles qu'elle dit appliquer. Jamais un résumé d'IA.
- **Comment** : par les mots, par les articles déjà lus pour le dossier, puis par le sens sur les mieux placés (``droit135.Sens``, moteur du poste).
- **Ce qui est rendu** : la référence, la date, le sommaire officiel et le texte entier. Une décision ancienne est datée ; celle qui n'applique que des articles disparus passe après les autres.
- **Limite dite** : la copie « CASS » ne contient que les arrêts publiés au Bulletin ; un arrêt absent n'est jamais dit inexistant.
Aucun réseau, aucune donnée du dossier écrite."""
from datetime import date
import re

from . import droit135 as D, legi56126 as L
from .common import fold

SCHEMA = '''
CREATE TABLE IF NOT EXISTS resumes(n INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, date TEXT NOT NULL, titrages TEXT NOT NULL, sommaire TEXT NOT NULL, corps TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS applique(article TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(article, id)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS applique_id ON applique(id);
CREATE VIRTUAL TABLE IF NOT EXISTS mots_resumes USING fts5(titrages, sommaire, corps, content='resumes', content_rowid='n', tokenize='unicode61 remove_diacritics 2');
'''
LUS, CLASSES, POIDS = 300, 40, (3.0, 2.0, 1.0)
CORPS_MAX = 20_000
_ANCIEN = re.compile(r"^(?:\d° ?:? ?)?(?:nouveau |ancien )?(code [^\d]*?|cgi|livre des procedures fiscales) ((?:[lrda]\.? ?\*?)?\d[\w.-]*(?: ?, ?(?:[lrda]\.? ?\*?)?\d[\w.-]*)*)")
_LOI = re.compile(r'^(?:loi|decret|ordonnance) (\d{2,4}-\d{1,5}) \d{4}-\d{2}-\d{2} art\. ([\d, -]+)')
# « articles 1648, alinéa 1, 2224 et 2232 du code civil », « article 22, alinéa 7, de la loi n° 89-462 » : toute la suite de numéros, puis le texte ; jamais deux articles de textes différents
_SUITE = re.compile(r"\barticles? ((?:(?!\barticles?\b|\bcode\b|\bloi\b|\bdecret\b|\bordonnance\b|\bconvention\b|\bdirective\b)[^;:()]){1,260}?),? ?(?:du |de la |de l.)(?:meme |nouveau |ancien )?"
                    r"(?=(code |livre des procedures|(?:loi|decret|ordonnance) n° ?(\d{2,4}-\d{1,5})))")
_ALINEA = re.compile(r'\balineas? \d{1,2}(?:er)?\b(?: (?:et|a) \d{1,2}(?:er)?\b)?|\b\d{1,2} ?°|\b[ivx]+\b(?=[ ,])|\b(?:paragraphes?|§) ?\d+|\bn° ?\S+|\b\d{1,2}(?:er)? (?:janvier|fevrier|mars|avril|mai|juin|juillet|aout|septembre|octobre|novembre|decembre) \d{4}')
_NUM = re.compile(r'\b(?:[lrda]\.? ?\*?)?\d+(?:-\d+)*\b')
# la Cour écrit le nom entier, l'avocat le sigle
_SIGLES = {'sarl': 'société à responsabilité limitée', 'sas': 'société par actions simplifiée', 'sci': 'société civile immobilière', 'cdi': 'contrat de travail à durée indéterminée', 'cdd': 'contrat de travail à durée déterminée',
           'vrp': 'représentant de commerce', 'ccmi': 'contrat de construction maison individuelle', 'vefa': 'vente en l’état futur d’achèvement', 'cse': 'comité social économique', 'jaf': 'juge aux affaires familiales'}


def cle(code, num):
    c = re.sub(r'^(?:nouveau|ancien) ', '', fold(str(code or '')).replace('’', "'")).strip()
    c = {'cgi': 'code general des impots', 'code rural': 'code rural et de la peche maritime'}.get(c, c)
    m = re.search(r'\b(\d{2,4}-\d{1,5})\b', c) if not c.startswith('code ') else None      # une loi ou un décret : son numéro suffit, quel que soit le titre écrit
    return '%s|%s' % ('n° ' + m[1] if m else c, L.cle_numero(num))


def articles_cites(liens):
    """{clé} des articles que la Cour dit appliquer : « Code civil 1134, 2011 » (anciennes fiches) ou « articles L. 1225-71 et L. 1235-3-1 du code du travail »."""
    from .references56108 import _code_apres, extraire
    out = set()
    for brut in liens:
        brut = ' '.join(str(brut or '').split())[:2000]
        m, loi = _ANCIEN.match(fold(brut)), _LOI.match(fold(brut))
        if loi:
            out |= {cle(loi[1], n) for n in _NUM.findall(loi[2])}
        elif m:
            out |= {cle(m[1], n) for n in _NUM.findall(m[2])}
        else:
            out |= {cle(r['code'], r['numero']) for r in extraire(brut) if r['type'] == 'article' and r['code']}
            plat = fold(brut).replace('’', "'")
            for m in _SUITE.finditer(plat):
                code = m[3] and 'loi n° ' + m[3] or _code_apres(plat, m.end())[0]
                if code:
                    out |= {cle(code, n) for n in _NUM.findall(_ALINEA.sub(' ', m[1]))}
    return out


def lire(racine, corpus, texte=''):
    """(titrages, sommaire, corps, {articles}) d'une fiche de la DILA ; None si rien ne peut y être cherché."""
    def dits(balise):
        return [' '.join(''.join(x.itertext()).split()) for x in racine.iter(balise)]
    titrages, sommaire = '\n'.join(dict.fromkeys(x for x in dits('SCT') if x)), '\n'.join(dict.fromkeys(x for x in dits('ANA') if x))
    liens = [''.join(x.itertext()) for x in racine.iter('LIEN') if x.get('typelien') == 'CITATION']
    if corpus == 'CONSTIT':
        nature = (racine.findtext('.//NATURE_QUALIFIEE') or racine.findtext('.//NATURE') or '').upper()
        if nature not in ('QPC', 'DC'):             # contentieux électoral et avis : sans usage ici
            return None
        return ' '.join((racine.findtext('.//TITRE') or '').split()), '', texte[:CORPS_MAX], articles_cites([texte[:CORPS_MAX]])
    return (titrages, sommaire, '', articles_cites([*liens, sommaire])) if titrages or sommaire else None


def poser(db, ident, jour, fiche):
    oter(db, ident)
    if fiche:
        titrages, sommaire, corps, articles = fiche
        db.execute('INSERT INTO resumes(id, date, titrages, sommaire, corps) VALUES(?,?,?,?,?)', (ident, jour, titrages, sommaire, corps))
        db.executemany('INSERT OR IGNORE INTO applique VALUES(?,?)', [(a, ident) for a in sorted(articles)])


def oter(db, ident):
    db.execute('DELETE FROM resumes WHERE id=?', (ident,))
    db.execute('DELETE FROM applique WHERE id=?', (ident,))


def indexer(db):
    """À la fin d'un import : l'index des mots est refait d'un coup (quelques secondes)."""
    db.execute("INSERT INTO mots_resumes(mots_resumes) VALUES('rebuild')")


def cherchable(config):
    from . import jurisprudence56128 as J
    if not J.chemin(config).exists():
        return False
    db = J.ouvrir(config)
    try:
        return db.execute('SELECT 1 FROM resumes LIMIT 1').fetchone() is not None
    finally:
        db.close()


def _encore_la(legi, articles, jour):
    """Une décision dont aucun article n'existe plus sous ce numéro applique un droit ancien."""
    for a in articles:
        code, num = a.rsplit('|', 1)
        ident = L.texte_de(legi, 'loi ' + code if code.startswith('n°') else code)
        if ident and legi.execute('SELECT 1 FROM articles WHERE legitext=? AND %s=? AND debut<=? AND fin>? LIMIT 1' % L._CLE, (ident, num, jour, jour)).fetchone():
            return True
    return False


def _sans_sigles(question):
    """« gérant de SARL » : le sommaire dit « société à responsabilité limitée »."""
    return str(question or '') + ''.join(' ' + _SIGLES[m] for m in dict.fromkeys(re.findall(r'[a-z]+', fold(str(question or '')))) if m in _SIGLES)


def chercher(config, question, refs=(), jour='', limite=5, sens=None):
    """[décision] : {'id', 'reference', 'titre', 'date', 'titrages', 'sommaire', 'texte', 'url', 'articles', 'commun' (articles du dossier qu'elle applique), 'ancien'}. ``refs`` : (code, numéro) déjà lus."""
    from . import jurisprudence56128 as J
    if not cherchable(config):
        return []
    jour, mots = str(jour or date.today().isoformat())[:10], D.termes(_sans_sigles(question))
    db, lus = J.ouvrir(config), {cle(c, n) for c, n in refs}
    legi = L.ouvrir(config) if L.etat(config)['cherchable'] else None
    try:
        rangs = {}
        if mots:
            for i, r in enumerate(db.execute('SELECT rowid FROM mots_resumes WHERE mots_resumes MATCH ? ORDER BY bm25(mots_resumes, ?, ?, ?) LIMIT ?', (' OR '.join(mots), *POIDS, LUS)).fetchall()):
                rangs[r[0]] = 1 / (30 + i)
        commun = {}
        for a in lus:                               # les arrêts qui appliquent un article du dossier : les plus récents d'abord ; un article cité partout ne dit rien
            ids = db.execute('SELECT r.n FROM applique a JOIN resumes r ON r.id=a.id WHERE a.article=? ORDER BY r.date DESC LIMIT 400', (a,)).fetchall()
            poids = 1 / (30 + len(ids) / 8)
            for r in ids:
                commun.setdefault(r[0], []).append(a)
                if r[0] in rangs or len(ids) < 400:
                    rangs[r[0]] = rangs.get(r[0], 0) + poids
        tous = []
        for n in sorted(rangs, key=lambda k: -rangs[k])[:CLASSES * 2]:
            r = db.execute('SELECT r.*, d.juridiction, d.formation, d.titre, d.solution, d.ecli, d.texte, d.corpus FROM resumes r JOIN decisions d ON d.id=r.id WHERE r.n=?', (n,)).fetchone()
            if r is None or r['date'] > jour:
                continue
            arts = [x[0] for x in db.execute('SELECT article FROM applique WHERE id=?', (r['id'],))]
            ancien = bool(legi is not None and arts and not _encore_la(legi, arts, jour))
            age = max(0, int(jour[:4]) - int(r['date'][:4] or 0))
            ancien = ancien or not arts and age > VIEUX
            tous.append((rangs[n] * (.45 if ancien else 1) * (1 - min(age, 40) * .008), {**dict(r), 'articles': arts, 'ancien': ancien, 'commun': commun.get(n, [])}))
        tous.sort(key=lambda x: -x[0])
        tous = tous[:CLASSES]
        proches = sens.proches(question, [(passage(d), d['id']) for _, d in tous]) if sens is not None and tous else {}
        if proches:
            ordre = {d['id']: i for i, (_, d) in enumerate(sorted(tous, key=lambda x: -proches.get(x[1]['id'], 0) * (.8 if x[1]['ancien'] else 1)))}
            tous = sorted(((1 / (10 + i) + 1.5 / (10 + ordre[d['id']]), d) for i, (_, d) in enumerate(tous)), key=lambda x: -x[0])
        return [_rendre(d, proches.get(d['id'])) for _, d in tous[:limite]]
    finally:
        db.close()
        if legi is not None:
            legi.close()


def passage(d):
    return '%s\n%s' % (d['titrages'][:500], (d['sommaire'] or d['corps'])[:1100])


_FORMATION = {'CHAMBRE_SOCIALE': 'chambre sociale', 'CHAMBRE_COMMERCIALE': 'chambre commerciale', 'CHAMBRE_CIVILE_1': '1re chambre civile', 'CHAMBRE_CIVILE_2': '2e chambre civile',
              'CHAMBRE_CIVILE_3': '3e chambre civile', 'CHAMBRE_CRIMINELLE': 'chambre criminelle', 'CHAMBRE_MIXTE': 'chambre mixte', 'ASSEMBLEE_PLENIERE': 'assemblée plénière'}
_MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')


def _rendre(d, score):
    an, mois, jour = (d['date'] + '--').split('-')[:3]
    quand = '%s %s %s' % ('1er' if jour == '01' else jour.lstrip('0'), _MOIS[int(mois) - 1], an) if mois.isdigit() and jour.isdigit() else d['date']
    m, c = re.search(r'\d{2,4}-\d{2}[.\d]*\d', d['titre']), re.match(r'ECLI:FR:CC:\d{4}:(\d+)\.(\d+)\.(\w+)', d['ecli'] or '')
    num = '%s-%s %s' % c.groups() if c else m[0] if m else ''
    ou = ', '.join(x for x in (d['juridiction'], _FORMATION.get(d['formation'], '')) if x)
    reference = '%s, %s%s' % (ou, quand, ', n° ' + num if num else '')
    return {'id': d['id'], 'reference': reference, 'titre': reference, 'date': d['date'], 'titrages': d['titrages'], 'sommaire': d['sommaire'], 'texte': d['texte'], 'solution': d['solution'],
            'url': 'https://www.legifrance.gouv.fr/%s/id/%s' % ('cons' if d['corpus'] == 'CONSTIT' else 'juri', d['id']), 'articles': d['articles'], 'commun': d['commun'], 'ancien': d['ancien'],
            'score': score}


# ------------------------------------------------------------------------------------------------ pour un dossier
QUESTIONS, CANDIDATS, RETENUES, RESUME = 4, 9, 3, 900
VIEUX = 30                      # au-delà, et sans article qui le rattache au droit actuel, l'arrêt est montré comme ancien
PROCHE = .5                     # sans IA pour choisir : sous cette proximité, l'arrêt n'est pas proposé


def _citable(d):
    """Sans numéro (avant 1962 environ), un arrêt ne peut être ni cité ni vérifié par le lecteur."""
    return ', n° ' in d['reference']


def invite(cadre, candidats):
    return cadre + ('\n\nTRAVAIL AVANT RÉDACTION. N’écris pas le document demandé. Voici des arrêts publiés, avec le sommaire officiel de la Cour :\n\n%s\n\nLesquels tranchent une question de ce '
                    'dossier, dans les mêmes circonstances ? Un arrêt qui parle du même sujet sans trancher la question ne sert pas. Un arrêt contraire à notre position sert aussi.\n'
                    'Réponds par une seule ligne : « retenir : 2, 5 » (trois au plus), ou « retenir : aucun ».') % '\n\n'.join(
                        '%d. %s%s\n%s' % (i, d['reference'], ' [droit ancien : ne le retiens que si la règle n’a pas changé]' if d['ancien'] else '', d['sommaire'][:RESUME]) for i, d in enumerate(candidats, 1))


def lire_choix(reponse, nombre):
    m = re.search(r'retenir\s*:?\s*([^\n]*)', str(reponse or ''), re.I)
    return list(dict.fromkeys(int(x) for x in re.findall(r'\d+', m[1]) if 1 <= int(x) <= nombre))[:RETENUES] if m else []


def pour_le_dossier(config, cadre, questions, refs, appeler, systeme='', jour='', sens=None):
    """Les arrêts que l'IA retient, parmi ceux que le programme a trouvés ; [] sans copie ou si aucun ne tranche. L'IA ne fait entrer aucun arrêt : elle choisit dans la liste."""
    if appeler is None or not cherchable(config):
        return []
    files = [[d for d in chercher(config, q['question'], list(q.get('articles') or ()) + list(refs), jour, 4, sens) if d['sommaire'] and _citable(d)] for q in questions if q.get('question')][:QUESTIONS]
    from itertools import zip_longest
    candidats = list({d['id']: d for rang in zip_longest(*files) for d in rang if d}.values())[:CANDIDATS]
    return [candidats[i - 1] for i in lire_choix(appeler(systeme, invite(cadre, candidats), None), len(candidats))] if candidats else []


def en_source(d, place):
    """La décision prête pour la rédaction : sommaire officiel puis texte entier s'il tient ; sinon le sommaire seul, et c'est dit. Jamais un texte coupé."""
    tete = 'Sommaire officiel de la Cour :\n%s' % d['sommaire'] if d['sommaire'] else ''
    entier = '\n\n'.join(x for x in (tete, 'Décision :\n' + d['texte']) if x)
    complet = len(entier) <= place and bool(d['texte'])
    if not complet and (not tete or len(tete) > place):
        return None
    titre = d['reference'] + ('' if complet else ' (sommaire officiel)') + (' [droit ancien : vérifiez les articles]' if d['ancien'] else '')
    return {'titre': titre, 'reference': d['reference'], 'texte': entier if complet else tete, 'url': d['url'], 'sur': complet and not d['ancien'], 'message': ''}


def pour_un_ecrit(config, question, refs, jour='', place=1800, limite=1, sens=None):
    """Sans IA pour choisir (courriel, réponse rapide) : le sommaire d'un arrêt qui applique un article lu et répond de près à la question ; sinon rien."""
    out = []
    for d in chercher(config, question, refs, jour, 4, sens) if refs else ():
        if d['sommaire'] and _citable(d) and d['commun'] and not d['ancien'] and (d['score'] or 0) >= PROCHE and len(d['sommaire']) + 40 <= place and len(out) < limite:
            place -= len(d['sommaire']) + 40
            out.append(d)
    return out

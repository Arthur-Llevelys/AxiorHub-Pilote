"""5.6.126 (lot PR) : rédiger à partir des précédents du cabinet — index des actes validés et banque de clauses.

Décision D3 de l'avocat (18 décembre 2026, secret professionnel) : d'un acte d'un autre client, on ne reprend que **la structure et les
clauses, pseudonymisées, jamais ses faits**.

- **Index** (``indexer``) : les actes du cabinet RELUS ET VALIDÉS (registre commun des livrables, ``prepared_items5689``, état « relu ») —
  contrats, conclusions, assignations, conventions, conditions générales — sont découpés en clauses (``playbook5689.decouper``). Seules
  les clauses sont gardées : préambule, comparution des parties, exposé des faits et de la procédure, bordereau et signatures sont
  ÉCARTÉS. Chaque clause est **pseudonymisée avant d'être enregistrée** (``pseudonymiser``) : noms des parties du dossier d'origine,
  dénominations en majuscules, personnes après une civilité, sociétés, adresses, courriels, téléphones et identifiants (motifs communs
  ``masquage56120``), montants et dates deviennent des marqueurs. Le texte d'origine n'est jamais conservé dans l'index ; le dossier
  d'origine n'est gardé que sous forme d'empreinte.
- **Banque de clauses** (``banque``) : clauses de l'index et des modèles du cabinet validés, rangées par type de clause, avec recherche.
- **À la rédaction** (``proposer`` ; branché dans la chaîne des missions pour « Préparer un document ») : les clauses les plus proches de
  la demande sont transmises comme précédents numérotés (P1, P2…), pseudonymisées ; chaque emprunt est signalé dans le texte produit
  (« [repris de P1] » devient « (repris du précédent P1 : … ) ») et listé dans le résultat. Les faits du dossier en cours restent les seuls
  faits transmis.
"""
from datetime import datetime, timezone
import hashlib
import json
import math
import re

from .common import Stop, fold

NATURES_INDEXEES = ('contrat', 'conclusions', 'assignation', 'convention', 'conditions_generales')
JOB = 'precedents56126_index'
MAX_CLAUSE = 2500
MAX_PROPOSITIONS = 3
SCORE_MIN = 0.12
EXPORT_EXCLUES = (('precedents56126_clauses', 'Banque de clauses pseudonymisées recalculée depuis les actes validés du cabinet (exportés) : '
                   'index, jamais une source.'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS precedents56126_clauses(id TEXT PRIMARY KEY, source TEXT NOT NULL, dossier_h TEXT NOT NULL, nature TEXT NOT NULL,
  type_clause TEXT NOT NULL, titre TEXT NOT NULL, texte TEXT NOT NULL, termes TEXT NOT NULL, origine TEXT NOT NULL DEFAULT 'precedent', cree TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS precedents56126_type ON precedents56126_clauses(type_clause);'''
# titres de parties qui ne sont pas des clauses réutilisables (faits, parties, procédure, pièces, signatures)
ECARTES = re.compile(r'(?i)^\s*(?:pr[ée]ambule|entre les soussign|d[ée]signation des parties|les parties|expos[ée]|rappel des faits|faits\b|'
                     r'proc[ée]dure|sur la proc[ée]dure|bordereau|liste des pi[èe]ces|pi[èe]ces communiqu|fait [àa]\b|signature)')
_MOTS_LEGAUX = frozenset(('ARTICLE', 'ARTICLES', 'PAR', 'CES', 'MOTIFS', 'PLAISE', 'TRIBUNAL', 'CONTRAT', 'CLAUSE', 'OBJET', 'DUREE', 'DURÉE', 'PRIX',
                          'RESILIATION', 'RÉSILIATION', 'CONFIDENTIALITE', 'CONFIDENTIALITÉ', 'EN', 'DROIT', 'SUR', 'LA', 'LE', 'LES', 'DE', 'DES', 'DU',
                          'ET', 'AU', 'AUX', 'TTC', 'HT', 'TVA', 'CGV', 'RGPD', 'SAS', 'SARL', 'SA', 'SCI', 'SNC', 'EURL', 'CPC', 'NDA', 'DISCUSSION',
                          'CONDITIONS', 'GENERALES', 'GÉNÉRALES', 'ANNEXE', 'PREAMBULE', 'PRÉAMBULE', 'RESPONSABILITE', 'RESPONSABILITÉ', 'GARANTIE',
                          'GARANTIES', 'LOI', 'APPLICABLE', 'JURIDICTION', 'COMPETENTE', 'COMPÉTENTE', 'FORCE', 'MAJEURE', 'ASSURANCE', 'PAIEMENT'))
_SOCIETE = re.compile(r"(?i)\b(soci[ée]t[ée]|SAS|SARL|SA|SCI|SNC|EURL|SASU|association)\s+([A-ZÀ-Ý][\w'’-]*(?:\s+[A-ZÀ-Ý][\w'’-]*){0,3})")
_CIVILITE = re.compile(r"\b(M\.|Mme|Mlle|Madame|Monsieur|Ma[îi]tre|Me|Dr)\s+([A-ZÀ-Ý][\w'’-]*(?:\s+[A-ZÀ-Ý][\w'’-]*){0,2})")
_MAJUSCULES = re.compile(r"(?<![\[\w])([A-ZÀ-Ý][A-ZÀ-Ý'’-]{2,}(?:\s+[A-ZÀ-Ý][A-ZÀ-Ý'’-]{2,})*)(?![\]\w])")   # jamais l'intérieur d'un marqueur
_COURRIEL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
_ADRESSE = re.compile(r"(?i)\b\d{1,4}(?:\s?(?:bis|ter))?,?\s+(?:rue|avenue|av\.|boulevard|bd|chemin|place|all[ée]e|impasse|quai|cours|route)\b[^,\n;]{2,60}")
_CP = re.compile(r'\b\d{5}\s+[A-ZÀ-Ý][\w’\'-]+(?:[\s-][A-ZÀ-Ý][\w’\'-]+)*')
_MONTANT = re.compile(r'(?i)\b\d{1,3}(?:[ \u00a0\u202f.]\d{3})*(?:,\d+)?\s*(?:€|euros?\b|EUR\b)')
_DATE = re.compile(r"(?i)\b\d{1,2}(?:er)?\s+(?:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+\d{4}\b"
                   r"|\b\d{1,2}/\d{1,2}/\d{4}\b|\b\d{4}-\d{2}-\d{2}\b")


def schema(desk):
    desk.db.executescript(SCHEMA)


def _maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _h(valeur):
    return hashlib.sha256(str(valeur).encode('utf-8')).hexdigest()[:16]


# ------------------------------------------------------------------------------------------------ pseudonymisation
def pseudonymiser(texte, noms=()):
    """Clause sans donnée identifiante : noms connus du dossier d'origine, sociétés, personnes, dénominations en majuscules, adresses,
    courriels, identifiants, montants et dates remplacés par des marqueurs."""
    from .masquage56120 import masquer
    t = str(texte or '')
    for nom in sorted({str(n).strip() for n in noms if len(str(n).strip()) >= 3}, key=len, reverse=True):
        t = re.sub(re.escape(nom), '[PARTIE]', t, flags=re.I)
    t = _COURRIEL.sub('[COURRIEL]', t)
    t = _ADRESSE.sub('[ADRESSE]', t)
    t = _CP.sub('[ADRESSE]', t)
    t = masquer(t)[0]
    t = _MONTANT.sub('[MONTANT]', t)
    t = _DATE.sub('[DATE]', t)
    t = _SOCIETE.sub(lambda m: m.group(1) + ' [SOCIÉTÉ]', t)
    t = _CIVILITE.sub(lambda m: m.group(1) + ' [PERSONNE]', t)
    t = _MAJUSCULES.sub(lambda m: m.group(0) if all(w.strip("'’-") in _MOTS_LEGAUX for w in m.group(0).split()) else '[PARTIE]', t)
    return re.sub(r'(\[PARTIE\])(?:\s*\[PARTIE\])+', r'\1', t)


def _noms_du_dossier(desk, matter):
    noms = set()
    try:
        from .common import load_matters
        m = next((x for x in load_matters(desk.c) if str(x.get('id')) == str(matter)), None) or {}
        for cle in ('client', 'title', 'name', 'adverse', 'opponent', 'label'):
            if m.get(cle):
                noms.add(str(m[cle]))
        for c in m.get('correspondents') or []:
            if c.get('name'):
                noms.add(str(c['name']))
    except Exception:   # noqa: BLE001
        pass
    try:
        for (nom,) in desk.db.execute('SELECT nom FROM dossier_parties5697 WHERE dossier_id=?', (matter,)):
            noms.add(str(nom))
    except Exception:   # noqa: BLE001
        pass
    return noms


# ------------------------------------------------------------------------------------------------ index
def termes(texte):
    from .competences56109 import termes as t
    return t(texte)


def clauses_reutilisables(paragraphes):
    from .playbook5689 import decouper
    out = []
    for c in decouper([p for p in paragraphes if str(p).strip()]):
        if c['id'] == 'preambule' or ECARTES.match(re.sub(r'^\s*(?:article\s+)?[\dIVX]+\s*[.)\-—–:]?\s*', '', c['titre'], flags=re.I)):
            continue
        corps = '\n'.join(c['paragraphes']).strip()
        if len(corps) < 40:
            continue
        out.append({'titre': c['titre'], 'type': c.get('type') or 'autre', 'texte': corps})
    return out


def indexer(desk, client=None, lire=None):
    """(Ré)indexe les actes validés ; ``lire(item) -> octets docx`` (par défaut : stockage du cabinet). Rend le nombre de clauses."""
    from .verification5689 import paragraphes
    schema(desk)
    try:
        rows = desk.db.execute("SELECT id, matter_id, kind, path, sha256 FROM prepared_items5689 WHERE review_state='reviewed' AND lifecycle='current'").fetchall()
    except Exception:   # noqa: BLE001 — registre absent : rien à indexer
        return 0
    if lire is None:
        from .office440 import dav_client
        c = client or dav_client(desk)
        lire = lambda item: c.download(c.stat(item['path']))   # noqa: E731
    n = 0
    for r in rows:
        if r['kind'] not in NATURES_INDEXEES or not str(r['path'] or '').lower().endswith('.docx'):
            continue
        source = _h('%s|%s' % (r['id'], r['sha256']))
        if desk.db.execute('SELECT 1 FROM precedents56126_clauses WHERE source=? LIMIT 1', (source,)).fetchone():
            continue
        try:
            raw = lire(r)
            paras = paragraphes(raw)
        except Exception:   # noqa: BLE001 — pièce illisible : ignorée
            continue
        noms = _noms_du_dossier(desk, r['matter_id'])
        for i, cl in enumerate(clauses_reutilisables(paras)):
            texte = pseudonymiser(cl['texte'], noms)[:MAX_CLAUSE]
            titre = pseudonymiser(cl['titre'], noms)[:200]
            desk.db.execute('INSERT OR REPLACE INTO precedents56126_clauses VALUES(?,?,?,?,?,?,?,?,?,?)',
                            (_h('%s|%d' % (source, i)), source, _h(r['matter_id']), r['kind'], cl['type'], titre, texte,
                             json.dumps(termes(titre + ' ' + texte)), 'precedent', _maintenant()))
            n += 1
    desk.db.commit()
    desk.audit('precedents56126_index', {'clauses': n})
    return n


def job(desk, args):
    """Travail de fond lancé à la validation d'un acte : indexation des actes validés non encore indexés."""
    return {'clauses': indexer(desk)}


# ------------------------------------------------------------------------------------------------ propositions et banque
def proposer(desk, texte, nature='', matter='', limite=MAX_PROPOSITIONS):
    """Clauses les plus proches de la demande (cosinus pondéré par la rareté des termes) ; ``[{'ref', 'titre', 'type', 'texte', 'score',
    'meme_dossier'}]``."""
    schema(desk)
    rows = desk.db.execute('SELECT * FROM precedents56126_clauses').fetchall()
    if not rows:
        return []
    demande = set(termes(texte))
    if not demande:
        return []
    freq = {}
    for r in rows:
        for t in set(json.loads(r['termes'])):
            freq[t] = freq.get(t, 0) + 1
    n = len(rows)
    poids = {t: math.log(1 + n / f) for t, f in freq.items()}
    notes = []
    for r in rows:
        vec = set(json.loads(r['termes']))
        commun = sum(poids.get(t, 0) ** 2 for t in vec & demande)
        norme = math.sqrt(sum(poids.get(t, 0) ** 2 for t in vec)) * math.sqrt(sum(poids.get(t, math.log(1 + n)) ** 2 for t in demande) or 1)
        score = commun / norme if norme else 0.0
        if nature and r['nature'] == nature:
            score += 0.05
        if score >= SCORE_MIN:
            notes.append((score, r))
    notes.sort(key=lambda x: (-x[0], x[1]['id']))
    out, vus = [], set()
    for score, r in notes:
        if r['texte'] in vus:
            continue
        vus.add(r['texte'])
        out.append({'ref': 'P%d' % (len(out) + 1), 'id': r['id'], 'titre': r['titre'], 'type': r['type_clause'], 'nature': r['nature'],
                    'texte': r['texte'], 'score': round(score, 3), 'meme_dossier': bool(matter) and r['dossier_h'] == _h(matter)})
        if len(out) >= limite:
            break
    return out


REGLE_EMPRUNT = ('Précédents du cabinet (clauses pseudonymisées d’actes validés) : tu peux reprendre leur structure et leur rédaction, '
                 'jamais leurs marqueurs entre crochets ([PARTIE], [MONTANT]…) ni des faits ; les faits viennent du seul dossier en cours. '
                 'Après toute phrase reprise d’un précédent, écris [repris de P1] (avec son numéro).')
_EMPRUNT = re.compile(r'\[\s*repris\s+de\s+(P\d{1,2})\s*\]', re.I)


def signaler_emprunts(texte, propositions):
    """« [repris de P1] » devient « (repris du précédent P1 : titre) » ; un numéro inconnu est retiré. Rend (texte, références utilisées)."""
    par = {p['ref']: p for p in propositions}
    utilises = []

    def rempl(m):
        p = par.get(m.group(1).upper())
        if not p:
            return ''
        if p['ref'] not in utilises:
            utilises.append(p['ref'])
        return '(repris du précédent %s : %s)' % (p['ref'], p['titre'][:80])
    return _EMPRUNT.sub(rempl, str(texte or '')), utilises


def banque(desk, recherche='', type_clause='', limite=200):
    """Banque de clauses par type : précédents indexés (pseudonymisés)."""
    schema(desk)
    rows = desk.db.execute('SELECT id, nature, type_clause, titre, texte FROM precedents56126_clauses ORDER BY type_clause, titre').fetchall()
    q = fold(recherche or '').lower().strip()
    out = {}
    for r in rows:
        if type_clause and r['type_clause'] != type_clause:
            continue
        if q and q not in fold(r['titre'] + ' ' + r['texte']).lower():
            continue
        out.setdefault(r['type_clause'], []).append({'id': r['id'], 'titre': r['titre'], 'nature': r['nature'], 'texte': r['texte']})
        if sum(len(v) for v in out.values()) >= limite:
            break
    return out


def section_html(desk, recherche=''):
    from html import escape as e
    b = banque(desk, recherche)
    if not b:
        return ('<section class="ax-card" id="banque-clauses"><h2>Banque de clauses</h2><p class="ax-muted">Aucune clause : les actes relus et validés '
                'du cabinet (contrats, conclusions, assignations) alimentent la banque, pseudonymisés et réduits à leurs clauses.</p></section>')
    corps = ''.join('<details><summary>%s (%d)</summary>%s</details>' % (e(t), len(v), ''.join(
        '<article class="pr126-clause"><h4>%s <small>%s</small></h4><p>%s</p></article>' % (e(c['titre']), e(c['nature']), e(c['texte'][:900]))
        for c in v)) for t, v in b.items())
    return ('<section class="ax-card" id="banque-clauses"><h2>Banque de clauses</h2><p class="vf-note">Clauses des actes validés du cabinet, '
            'pseudonymisées (noms, montants, dates, adresses remplacés), jamais leurs faits.</p>%s</section>') % corps

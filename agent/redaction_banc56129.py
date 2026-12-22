"""5.6.129 (lots QR et PR2) : banc public de rédaction — cas fictifs, séparation réglage / vérification, notation automatique partielle.

Données : ``bench/public56129/redaction/`` (dépôt), figées par ``manifeste.json`` (empreintes SHA-256) :
- ``reglage.json`` : cas servis au réglage des consignes et des exemples (identifiants ``RDR-…``) ;
- ``verification.json`` : cas JAMAIS servis au réglage (identifiants ``RDV-…``) ; ils mesurent seulement ;
- ``references/<id>.md`` : la référence de chaque cas, rédigée pendant le développement (décision D4 du 22 décembre 2026) ;
- ``grille.json`` et ``grille.md`` : la grille de notation (barème sur 100) ; ``citations-verifiees.json`` : les textes cités par les
  références et la source officielle où chacun a été relu.

Règles tenues ici :
- **Fonctions pures** : lecture des fichiers du banc, calculs ; aucun appel réseau, aucun modèle, aucune écriture hors de ``ecrire_*``
  demandé explicitement par la ligne de commande. Les sorties d'un modèle arrivent déjà rédigées (fichier ``{id: texte}``).
- **Séparation stricte** : ``servir_au_reglage`` est le seul chemin qui livre une référence avec sa consigne (exemples, réglage) ; il
  refuse tout cas du jeu de vérification (``VerificationInterdite``). ``jeu_de_reglage`` contrôle qu'aucun identifiant, aucune consigne
  et aucune référence du jeu de vérification ne s'y retrouve.
- **Notation automatique PARTIELLE** : structure, éléments attendus présents, citations au format vérifiable, longueur (55 points sur
  100). Exactitude et ton (45 points) restent à une relecture humaine : ``null`` dans le rapport tant qu'elle n'est pas faite. Aucune
  note n'est inventée ; un cas sans sortie est « absent », noté 0.

Ligne de commande (développement, jamais sur le serveur du cabinet) :
    python -m agent.redaction_banc56129 consignes --jeu verification --sortie consignes.jsonl
    python -m agent.redaction_banc56129 noter --jeu verification --sorties sorties.json --modele gemma4-e2b --sortie rapport.json
    python -m agent.redaction_banc56129 references --jeu reglage
    python -m agent.redaction_banc56129 manifeste
"""
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

VERSION = 1
BANC = Path(__file__).resolve().parent.parent / 'bench' / 'public56129'
RACINE = BANC / 'redaction'
JEUX = ('reglage', 'verification')
PREFIXES = {'reglage': 'RDR-', 'verification': 'RDV-'}
LANGUES = ('fr', 'en', 'de', 'es')
GENRES = {'courrier_confrere': 'Courrier à un confrère', 'mise_en_demeure': 'Mise en demeure', 'conclusions': 'Conclusions courtes',
          'note_synthese': 'Note de synthèse', 'clause': 'Clause de contrat'}
CRITERES = ('exactitude', 'structure', 'ton', 'citations', 'completude', 'longueur')
MANUELS = ('exactitude', 'ton')
MANIFESTE = 'manifeste.json'
ID_RX = re.compile(r'^RD[RV]-(FR|EN|DE|ES)-\d{2}$')


class JeuInvalide(ValueError):
    """Fichier du banc illisible, incomplet ou mélangé."""


class VerificationInterdite(ValueError):
    """Un cas du jeu de vérification a été présenté au réglage."""


# ================================================================================================ normalisation
def plier(texte):
    """Minuscules, sans accents ni espaces insécables, apostrophes droites, espaces réduits."""
    t = unicodedata.normalize('NFKD', str(texte or ''))
    t = ''.join(c for c in t if not unicodedata.combining(c))
    t = t.replace('’', "'").replace('ß', 'ss').replace('\u00a0', ' ').replace('\u202f', ' ')
    return re.sub(r'\s+', ' ', t.lower()).strip()


def mots(texte):
    return len(re.findall(r'\w+', str(texte or ''), re.UNICODE))


def _sha(octets):
    """Empreinte indépendante des fins de ligne (un dépôt extrait sous Windows peut porter des CRLF)."""
    return hashlib.sha256(octets.replace(b'\r\n', b'\n')).hexdigest()


# ================================================================================================ chargement
def _racine(racine):
    return Path(racine) if racine else RACINE


def charger_grille(racine=None):
    p = _racine(racine) / 'grille.json'
    try:
        g = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise JeuInvalide('grille_illisible') from None
    ids = [c.get('id') for c in g.get('criteres') or []]
    if tuple(ids) != CRITERES or sum(int(c.get('points') or 0) for c in g['criteres']) != 100:
        raise JeuInvalide('grille_incoherente')
    return g


def bareme(grille):
    return {c['id']: int(c['points']) for c in grille['criteres']}


def _controler_cas(c, nom):
    a = c.get('attendu')
    if (not isinstance(c, dict) or not ID_RX.match(str(c.get('id') or '')) or not str(c['id']).startswith(PREFIXES[nom])
            or c.get('jeu') != nom or c.get('langue') not in LANGUES or c.get('genre') not in GENRES
            or c['id'].split('-')[1].lower() != c['langue'] or not str(c.get('consigne') or '').strip()
            or not isinstance(a, dict) or not isinstance(c.get('donnees'), dict) or not c.get('sections')):
        raise JeuInvalide('cas_invalide:%s' % (c.get('id') if isinstance(c, dict) else '?'))
    for cle in ('structure', 'doit_contenir'):
        groupes = a.get(cle)
        if not isinstance(groupes, list) or not groupes or not all(isinstance(g, list) and g and all(isinstance(x, str) and x for x in g)
                                                                   for g in groupes):
            raise JeuInvalide('attendu_invalide:%s:%s' % (c['id'], cle))
    if not all(isinstance(x, str) for x in a.get('ne_doit_pas_contenir') or []):
        raise JeuInvalide('attendu_invalide:%s:ne_doit_pas_contenir' % c['id'])
    if not all(isinstance(x, str) for x in (a.get('citations_attendues') or []) + (a.get('citations_admises') or [])):
        raise JeuInvalide('attendu_invalide:%s:citations' % c['id'])
    lg = a.get('longueur') or {}
    if not (isinstance(lg.get('min_mots'), int) and isinstance(lg.get('max_mots'), int) and 0 < lg['min_mots'] < lg['max_mots']):
        raise JeuInvalide('attendu_invalide:%s:longueur' % c['id'])
    if c.get('reference') != 'references/%s.md' % c['id']:
        raise JeuInvalide('reference_invalide:%s' % c['id'])


def charger_jeu(nom, racine=None):
    """Jeu ``reglage`` ou ``verification`` contrôlé : chaque cas porte le nom de SON jeu, son préfixe et sa référence. ``JeuInvalide``."""
    if nom not in JEUX:
        raise JeuInvalide('jeu_inconnu')
    p = _racine(racine) / ('%s.json' % nom)
    try:
        brut = p.read_bytes()
        d = json.loads(brut.decode('utf-8'))
    except (OSError, ValueError):
        raise JeuInvalide('jeu_illisible:%s' % nom) from None
    if not isinstance(d, dict) or d.get('jeu') != nom or not isinstance(d.get('cas'), list) or not d['cas']:
        raise JeuInvalide('jeu_invalide:%s' % nom)
    vus = set()
    for c in d['cas']:
        _controler_cas(c, nom)
        if c['id'] in vus:
            raise JeuInvalide('identifiant_double:%s' % c['id'])
        vus.add(c['id'])
    return {'jeu': nom, 'version': d.get('version', 1), 'cabinet': d.get('cabinet') or {}, 'cas': d['cas'], 'empreinte': _sha(brut),
            'nombre': len(d['cas'])}


def _signature(c):
    return plier(c.get('consigne')) + '|' + plier(c.get('document'))


def jeu_de_reglage(racine=None):
    """Le jeu de réglage, après contrôle qu'il ne partage RIEN avec le jeu de vérification (identifiants, consignes, références)."""
    reglage = charger_jeu('reglage', racine)
    verif = charger_jeu('verification', racine)
    ids_v = {c['id'] for c in verif['cas']}
    sig_v = {_signature(c) for c in verif['cas']}
    ref_v = {c['reference'] for c in verif['cas']}
    for c in reglage['cas']:
        if c['id'] in ids_v or _signature(c) in sig_v or c['reference'] in ref_v:
            raise VerificationInterdite('fuite:%s' % c['id'])
    return reglage


def charger_tous(racine=None):
    return {'reglage': jeu_de_reglage(racine), 'verification': charger_jeu('verification', racine)}


def reference(cas, racine=None):
    p = _racine(racine) / cas['reference']
    try:
        return p.read_text(encoding='utf-8')
    except OSError:
        raise JeuInvalide('reference_absente:%s' % cas['id']) from None


def servir_au_reglage(cas_liste, racine=None):
    """SEUL chemin qui livre consigne ET référence ensemble (exemples, réglage des consignes). Refuse tout cas de vérification."""
    out = []
    for c in cas_liste:
        if not isinstance(c, dict) or c.get('jeu') != 'reglage' or not str(c.get('id') or '').startswith(PREFIXES['reglage']):
            raise VerificationInterdite('cas_de_verification_refuse:%s' % (c.get('id') if isinstance(c, dict) else '?'))
        out.append({'id': c['id'], 'langue': c['langue'], 'genre': c['genre'], 'consigne': consigne_modele(c),
                    'reference': reference(c, racine)})
    return out


# ================================================================================================ consignes envoyées au modèle
SYSTEMES = {
    'fr': ('Tu es l’assistant de rédaction d’un cabinet d’avocats. Rédige en français le document demandé, complet et prêt à relire. '
           'N’invente aucun fait, montant, date ni nom : utilise seulement les données fournies ; s’il manque une donnée, écris '
           '[À COMPLÉTER : …]. Cite un texte seulement si tu es sûr de son numéro et de son code ; sinon, écris [à vérifier] juste après la '
           'référence.'),
    'en': ('You are the drafting assistant of a law firm. Write the requested document in English, complete and ready for review. Do not '
           'invent any fact, amount, date or name: use only the data provided; if something is missing, write [TO BE COMPLETED: …]. Cite a '
           'statute only if you are sure of its section and title; otherwise write [to be verified] right after the reference.'),
    'de': ('Du bist der Entwurfsassistent einer Anwaltskanzlei. Verfasse das verlangte Schriftstück auf Deutsch, vollständig und '
           'prüffertig. Erfinde keine Tatsachen, Beträge, Daten oder Namen: verwende nur die gelieferten Angaben; fehlt etwas, schreibe '
           '[ZU ERGÄNZEN: …]. Zitiere eine Vorschrift nur, wenn Paragraf und Gesetz sicher sind; sonst schreibe [zu prüfen] direkt danach.'),
    'es': ('Eres el asistente de redacción de un despacho de abogados. Redacta en español el documento solicitado, completo y listo para '
           'revisar. No inventes hechos, importes, fechas ni nombres: utiliza solo los datos facilitados; si falta un dato, escribe '
           '[A COMPLETAR: …]. Cita una norma solo si estás seguro del artículo y del texto; si no, escribe [a verificar] justo después.'),
}
ETIQUETTES = {
    'fr': ('Document', 'Consigne', 'Données', 'Pièce fournie', 'Plan attendu', 'Cabinet'),
    'en': ('Document', 'Instruction', 'Data', 'Document provided', 'Expected outline', 'Firm'),
    'de': ('Schriftstück', 'Auftrag', 'Angaben', 'Vorliegendes Dokument', 'Erwartete Gliederung', 'Kanzlei'),
    'es': ('Documento', 'Instrucción', 'Datos', 'Documento aportado', 'Estructura esperada', 'Despacho'),
}


def consigne_modele(cas, cabinet=None):
    """``{'systeme', 'utilisateur'}`` : ce qui part au modèle. Jamais la référence, jamais l'attendu."""
    lg = cas['langue']
    e = ETIQUETTES[lg]
    lignes = ['%s : %s' % (e[0], cas.get('titre') or GENRES[cas['genre']]), '%s : %s' % (e[1], cas['consigne'])]
    if cabinet:
        lignes.append('%s : %s' % (e[5], ' ; '.join('%s' % v for v in cabinet.values() if v)))
    lignes.append('%s :' % e[2])
    lignes += ['- %s : %s' % (k, v) for k, v in cas['donnees'].items()]
    if cas.get('document'):
        lignes += ['%s :' % e[3], str(cas['document'])]
    lignes.append('%s : %s' % (e[4], ' ; '.join(s['titre'] for s in cas['sections'])))
    return {'systeme': SYSTEMES[lg], 'utilisateur': '\n'.join(lignes)}


def consignes(jeu):
    return [dict({'id': c['id'], 'langue': c['langue'], 'genre': c['genre']}, **consigne_modele(c, jeu.get('cabinet'))) for c in jeu['cas']]


# ================================================================================================ citations
SOURCES = {
    'fr': (('code de procedure civile', 'CPC'), ('code civil', 'CC'), ('c. civ', 'CC'), ('code de commerce', 'CCOM'),
           ('code du travail', 'CT'), ('code de la consommation', 'CCONSO'), ('cpc', 'CPC'), ('loi', 'LOI'), ('decret', 'DECRET'),
           ('ordonnance', 'ORDONNANCE'), ('reglement', 'REGLEMENT'), ('directive', 'DIRECTIVE')),
    'es': (('codigo civil', 'CC-ES'), ('ley de enjuiciamiento civil', 'LEC'), ('ley 3/2004', 'LEY-3/2004'), ('ley', 'LEY'),
           ('real decreto', 'RD')),
    'de': (('bgb', 'BGB'), ('zpo', 'ZPO'), ('hgb', 'HGB'), ('gg', 'GG')),
    'en': (('late payment of commercial debts (interest) act 1998', 'LPCDA1998'), ('unfair contract terms act 1977', 'UCTA1977')),
}
MARQUES = ('[a verifier', '[to be verified', '[zu prufen', '[a verificar')   # « [à vérifier : motif] » admis
_NUM = r'(?:[lrd]\.?\s?)?\d+(?:-\d+)*'
ART_RX = re.compile(r"\b(?:articles?|articulos?|arts?\.)\s+(%s(?:\s*(?:,|et|y|and)\s*%s)*)" % (_NUM, _NUM))
PARA_RX = re.compile(r'§§?\s*(\d+[a-z]?(?:\s*abs\.?\s*\d+)?(?:\s*(?:,|und)\s*\d+[a-z]?(?:\s*abs\.?\s*\d+)?)*)')
SECTION_RX = re.compile(r'\b(?:sections?|ss?\.)\s*(\d+[a-z]?)(?:\(\d+\))*')
ACT_RX = re.compile(r"\b((?:[a-z()']+ ){1,8}act \d{4})")
# renvoi à un article du contrat lui-même (« l'article 9 du contrat ») : pas une citation juridique
INTERNE_RX = re.compile(r"^[\s,]*(?:du|de ce|de cette|de la|des|del|de los|de las|de l')?\s*(?:present |presente |meme |misma )?"
                        r"(?:contrat|conditions generales|lettre d'intention|bon de commande|contrato|condiciones generales)\b")
# titre d'article ou de clause d'un contrat (« Article 12 – Force majeure ») : une numérotation, pas une citation
TITRE_RX = re.compile(r'^\W*(?:article|articulo|clause|clausula|section|artikel|§)\s*\d+(?:\.\d+)*\s*(?:[-–—:.)]|$)', re.I)


def _numeros(groupe):
    nums = re.split(r'\s*(?:,|\bet\b|\by\b|\band\b|\bund\b)\s*', groupe)
    out = []
    for n in nums:
        n = re.sub(r'\s*abs\.?\s*\d+', '', n.strip())
        n = re.sub(r'^([lrd])\.?\s?', lambda m: m.group(1).upper(), n)
        if n:
            out.append(n)
    return out


def _source(langue, suite):
    """Code de la source nommée au début de ``suite`` (40 caractères, sans autre article entre-temps), sinon ``None``."""
    fenetre = re.split(r'\b(?:articles?|articulos?|art\.|§|sections?)\b', suite[:40])[0]
    meilleur = None
    for phrase, code in SOURCES.get(langue, ()):
        m = re.search(r'(?<![a-z])%s(?![a-z])' % re.escape(phrase), fenetre)
        if m and (meilleur is None or m.start() < meilleur[0]):
            meilleur = (m.start(), code)
    return meilleur[1] if meilleur else None


def _marquee(suite):
    return any(m in suite[:60] for m in MARQUES)


def citations(texte, langue):
    """Citations relevées dans le texte plié : ``[{'cle', 'texte', 'complete', 'marquee'}]``. Complète = numéro ET texte nommé."""
    t = plier('\n'.join(l for l in str(texte or '').splitlines() if not TITRE_RX.match(plier(l))))
    out = []
    if langue in ('fr', 'es'):
        for m in ART_RX.finditer(t):
            suite = t[m.end():]
            if INTERNE_RX.match(suite):
                continue
            src = _source(langue, suite)
            for n in _numeros(m.group(1)):
                out.append({'cle': '%s %s' % (src, n) if src else '? %s' % n, 'texte': t[m.start():m.end() + 30].strip(),
                            'complete': bool(src), 'marquee': _marquee(suite)})
    elif langue == 'de':
        t = re.sub(r'\s*(?:abs\.?|absatz|satz|nr\.?)\s*\d+(?:\s*(?:,|und)\s*\d+)*', '', t)   # « § 288 Abs. 2 und 5 BGB » : § 288 BGB
        for m in PARA_RX.finditer(t):
            suite = t[m.end():]
            src = _source('de', suite)
            for n in _numeros(m.group(1)):
                out.append({'cle': '%s %s' % (src, n) if src else '? %s' % n, 'texte': t[m.start():m.end() + 10].strip(),
                            'complete': bool(src), 'marquee': _marquee(suite)})
    elif langue == 'en':
        for m in SECTION_RX.finditer(t):
            suite = t[m.end():m.end() + 100]
            act = ACT_RX.search(suite)
            src = None
            if act:
                nom = re.sub(r'^(?:of |the )+', '', act.group(1).strip())
                src = dict(SOURCES['en']).get(nom) or nom.upper()
            out.append({'cle': '%s %s' % (src, m.group(1)) if src else '? %s' % m.group(1), 'texte': t[m.start():m.end() + 60].strip(),
                        'complete': bool(src), 'marquee': _marquee(t[m.end():])})
    return out


# ================================================================================================ notation
def _present(texte_plie, alternatives):
    return any(plier(a) in texte_plie for a in alternatives)


def noter_cas(cas, texte, grille):
    """Notation automatique partielle d'UN texte. Les critères manuels restent ``None`` (relecture humaine)."""
    b = bareme(grille)
    a = cas['attendu']
    t = plier(texte)
    absent = not t
    # structure
    manquants_s = [g[0] for g in a['structure'] if not _present(t, g)]
    structure = b['structure'] * (len(a['structure']) - len(manquants_s)) / len(a['structure'])
    # complétude
    manquants_c = [g[0] for g in a['doit_contenir'] if not _present(t, g)]
    interdits = [x for x in a.get('ne_doit_pas_contenir') or [] if plier(x) in t]
    completude = b['completude'] * (len(a['doit_contenir']) - len(manquants_c)) / len(a['doit_contenir'])
    completude = max(0.0, completude - 4 * len(interdits))
    # citations
    vues = citations(texte, cas['langue'])
    attendues = list(dict.fromkeys(a.get('citations_attendues') or []))
    admises = set(attendues) | set(a.get('citations_admises') or [])
    cles = {c['cle'] for c in vues}
    manquantes = [x for x in attendues if x not in cles]
    incompletes = [c['texte'] for c in vues if not c['complete'] and not c['marquee']]
    non_listees = sorted({c['cle'] for c in vues if c['complete'] and c['cle'] not in admises and not c['marquee']})
    part_format = 5 * ((len(vues) - len(incompletes)) / len(vues) if vues else 1.0)
    if attendues:
        part_attendues = 10 * (len(attendues) - len(manquantes)) / len(attendues)
    else:
        part_attendues = 10.0 if not non_listees else 5.0
    cit = 0.0 if absent else (part_format + part_attendues) * b['citations'] / 15
    # longueur
    n = mots(texte)
    lo, hi = a['longueur']['min_mots'], a['longueur']['max_mots']
    if lo <= n <= hi:
        longueur = float(b['longueur'])
    elif 0.75 * lo <= n <= 1.25 * hi:
        longueur = b['longueur'] / 2
    else:
        longueur = 0.0
    criteres = {
        'exactitude': {'points': None, 'max': b['exactitude'], 'mode': 'manuel'},
        'structure': {'points': round(structure, 2), 'max': b['structure'], 'mode': 'automatique', 'manquants': manquants_s},
        'ton': {'points': None, 'max': b['ton'], 'mode': 'manuel'},
        'citations': {'points': round(cit, 2), 'max': b['citations'], 'mode': 'automatique_partiel',
                      'relevees': sorted(cles), 'attendues_manquantes': manquantes, 'incompletes': incompletes, 'non_listees': non_listees,
                      'marquees_a_verifier': sorted({c['cle'] for c in vues if c['marquee']})},
        'completude': {'points': round(completude, 2), 'max': b['completude'], 'mode': 'automatique_partiel', 'manquants': manquants_c,
                       'interdits': interdits},
        'longueur': {'points': round(longueur, 2), 'max': b['longueur'], 'mode': 'automatique', 'mots': n, 'attendu': [lo, hi]},
    }
    auto = round(sum(v['points'] for v in criteres.values() if v['points'] is not None), 2)
    return {'id': cas['id'], 'langue': cas['langue'], 'genre': cas['genre'], 'absent': absent, 'mots': n, 'criteres': criteres,
            'auto': auto, 'auto_max': sum(v['max'] for k, v in criteres.items() if k not in MANUELS)}


def lire_sorties(donnees):
    """``{id: texte}`` depuis un objet ``{id: texte}`` ou une liste ``[{'id', 'texte'}]`` ; autre forme : ``JeuInvalide``."""
    if isinstance(donnees, dict):
        return {str(k): str(v or '') for k, v in donnees.items()}
    if isinstance(donnees, list) and all(isinstance(x, dict) and 'id' in x for x in donnees):
        return {str(x['id']): str(x.get('texte') or '') for x in donnees}
    raise JeuInvalide('sorties_invalides')


def _moyenne(valeurs):
    v = [x for x in valeurs if x is not None]
    return round(sum(v) / len(v), 2) if v else None


def rapport(jeu, sorties, grille=None, modele='', racine=None, machine=None, le=None):
    """Rapport JSON (dict) : note automatique de chaque cas, note de la référence sur le même barème, écart ; synthèse par langue et genre.

    ``sorties`` : ``{id: texte}``. Un identifiant inconnu du jeu est ignoré et signalé. ``le`` et ``machine`` : fournis par l'appelant
    (rien n'est lu de l'horloge ni de la machine ici)."""
    grille = grille or charger_grille(racine)
    sorties = lire_sorties(sorties)
    ids = [c['id'] for c in jeu['cas']]
    lignes = []
    for c in jeu['cas']:
        r = noter_cas(c, sorties.get(c['id'], ''), grille)
        ref = noter_cas(c, reference(c, racine), grille)
        r['reference_auto'] = ref['auto']
        r['ecart_auto'] = round(ref['auto'] - r['auto'], 2)
        lignes.append(r)

    def groupe(cle):
        out = {}
        for r in lignes:
            out.setdefault(r[cle], []).append(r)
        return {k: {'cas': len(v), 'auto_moyenne': _moyenne([x['auto'] for x in v]),
                    'reference_auto_moyenne': _moyenne([x['reference_auto'] for x in v])} for k, v in sorted(out.items())}
    return {
        'banc': 'AxiorHub Pilote — banc public 5.6.129, rédaction', 'version': VERSION, 'jeu': jeu['jeu'], 'empreinte_jeu': jeu['empreinte'],
        'modele': str(modele or ''), 'machine': machine, 'le': le,
        'bareme': bareme(grille), 'auto_max': lignes[0]['auto_max'] if lignes else 0, 'manuel_max': sum(bareme(grille)[k] for k in MANUELS),
        'cas': lignes,
        'synthese': {'cas': len(lignes), 'rendus': sum(1 for r in lignes if not r['absent']),
                     'auto_moyenne': _moyenne([r['auto'] for r in lignes]),
                     'reference_auto_moyenne': _moyenne([r['reference_auto'] for r in lignes]),
                     'ecart_auto_moyen': _moyenne([r['ecart_auto'] for r in lignes]),
                     'par_langue': groupe('langue'), 'par_genre': groupe('genre')},
        'ignores': sorted(k for k in sorties if k not in ids),
        'limites': ['Notation automatique partielle : exactitude et ton (%d points) demandent une relecture humaine.'
                    % sum(bareme(grille)[k] for k in MANUELS),
                    'Une citation « complète » a un numéro et un texte nommé ; son contenu n’est pas contrôlé ici.',
                    'La correspondance des éléments attendus est textuelle : une paraphrase juste peut être comptée manquante.'],
    }


def combiner(rapport_auto, notes_manuelles, grille=None, racine=None):
    """Ajoute les notes humaines ``{id: {'exactitude': x, 'ton': y}}`` (bornées au barème) et le total sur 100 des cas relus."""
    b = bareme(grille or charger_grille(racine))
    out = json.loads(json.dumps(rapport_auto))
    for r in out['cas']:
        n = notes_manuelles.get(r['id']) if isinstance(notes_manuelles, dict) else None
        if not isinstance(n, dict):
            r['total'] = None
            continue
        complet = True
        for k in MANUELS:
            v = n.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= b[k]:
                r['criteres'][k]['points'] = float(v)
            else:
                complet = False
        r['total'] = round(r['auto'] + sum(r['criteres'][k]['points'] for k in MANUELS), 2) if complet else None
    out['synthese']['total_moyen_cas_relus'] = _moyenne([r.get('total') for r in out['cas']])
    return out


def rapport_json(r):
    return json.dumps(r, ensure_ascii=False, indent=1, sort_keys=True) + '\n'


# ================================================================================================ manifeste (jeu figé)
def calculer_manifeste(racine=None):
    base = _racine(racine)
    fichiers = sorted(p for p in base.rglob('*') if p.is_file() and p.name != MANIFESTE)
    return {'version': VERSION, 'fichiers': {p.relative_to(base).as_posix(): _sha(p.read_bytes()) for p in fichiers}}


def controler_manifeste(racine=None):
    """Différences entre le banc et son manifeste : ``[]`` si le jeu est intact."""
    base = _racine(racine)
    try:
        attendu = json.loads((base / MANIFESTE).read_text(encoding='utf-8'))['fichiers']
    except (OSError, ValueError, KeyError, TypeError):
        return ['manifeste_illisible']
    reel = calculer_manifeste(base)['fichiers']
    diff = ['modifie:%s' % k for k in sorted(attendu) if k in reel and reel[k] != attendu[k]]
    diff += ['absent:%s' % k for k in sorted(attendu) if k not in reel]
    diff += ['non_declare:%s' % k for k in sorted(reel) if k not in attendu]
    return diff


# ================================================================================================ ligne de commande
def main(argv=None):
    import argparse
    a = argparse.ArgumentParser(prog='python -m agent.redaction_banc56129', description='Banc public de rédaction (cas fictifs).')
    sous = a.add_subparsers(dest='commande', required=True)
    c1 = sous.add_parser('consignes', help='consignes à envoyer au modèle (JSON Lines), sans référence')
    c1.add_argument('--jeu', choices=JEUX, default='verification')
    c1.add_argument('--sortie', default='')
    c2 = sous.add_parser('noter', help='notation automatique partielle de sorties {id: texte}')
    c2.add_argument('--jeu', choices=JEUX, default='verification')
    c2.add_argument('--sorties', required=True)
    c2.add_argument('--modele', default='')
    c2.add_argument('--machine', default='')
    c2.add_argument('--le', default='')
    c2.add_argument('--manuelles', default='', help='notes humaines {id: {"exactitude": x, "ton": y}}')
    c2.add_argument('--sortie', default='')
    c3 = sous.add_parser('references', help='note les références elles-mêmes (contrôle du banc)')
    c3.add_argument('--jeu', choices=JEUX, default='reglage')
    c4 = sous.add_parser('manifeste', help='contrôle (ou, avec --ecrire, réécrit) le manifeste du banc')
    c4.add_argument('--ecrire', action='store_true')
    o = a.parse_args(argv)
    try:
        if o.commande == 'manifeste':
            if o.ecrire:
                (RACINE / MANIFESTE).write_text(json.dumps(calculer_manifeste(), ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                                                encoding='utf-8')
                return 0
            diff = controler_manifeste()
            sys.stdout.write(('\n'.join(diff) if diff else 'Banc intact.') + '\n')
            return 1 if diff else 0
        jeu = jeu_de_reglage() if o.jeu == 'reglage' else charger_jeu('verification')
        if o.commande == 'consignes':
            texte = ''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in consignes(jeu))
            if o.sortie:
                Path(o.sortie).write_text(texte, encoding='utf-8')
            else:
                sys.stdout.write(texte)
            return 0
        if o.commande == 'references':
            r = rapport(jeu, {c['id']: reference(c) for c in jeu['cas']}, modele='références du banc')
            sys.stdout.write(rapport_json(r))
            return 0
        sorties = json.loads(Path(o.sorties).read_text(encoding='utf-8'))
        r = rapport(jeu, sorties, modele=o.modele, machine=o.machine or None, le=o.le or None)
        if o.manuelles:
            r = combiner(r, json.loads(Path(o.manuelles).read_text(encoding='utf-8')))
        if o.sortie:
            Path(o.sortie).write_text(rapport_json(r), encoding='utf-8')
        else:
            sys.stdout.write(rapport_json(r))
        return 0
    except (JeuInvalide, VerificationInterdite, OSError, ValueError) as ex:
        sys.stderr.write('Banc : %s\n' % ex)
        return 2


if __name__ == '__main__':
    sys.exit(main())

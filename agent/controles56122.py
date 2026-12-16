"""5.6.122 (lot CJ5, cahier joint § 39, tickets A1 à A3) : contrôles déterministes d'un dossier, sans modèle de langage (ils restent
utilisables pendant la pause de l'IA) et sans appel réseau.

**A1 — « Vérifier à la date du contrat »** (``versions_a_date``) : une référence et deux dates ; chaque date est résolue SÉPARÉMENT auprès
des sources locales déclarées (``RESOLVEURS_TEXTES`` : table des textes de procédure relevés pour la recette ``textes_dates56122`` ; index des
textes validés par le cabinet, réglage ``textes_valides56122``, même format que le serveur MCP local ``mcp_sources56122``). Chaque réponse
garde son identifiant, sa source primaire, sa borne de début, sa borne de fin EXCLUSIVE, la date de consultation, le passage et son
empreinte. Les différences sont affichées et la question transitoire est isolée, jamais tranchée. Une lacune, un chevauchement ou une
version « actuelle » servie sans borne de début suspend la conclusion. Deux reprises de la même base (même hôte) ne comptent que pour une
preuve. Un connecteur distant (VeriActa, Fontes…) ne s'ajoute aux résolveurs qu'après sa qualification réelle (décision du lot CJ6).

**A2 — « Vérifier les parties », registres étrangers** (``releve_registre``, ``appliquer_registre``) : Suisse (IDE, canton, pouvoirs de
signature), Belgique (BCE, pouvoirs publiés, comptes annuels BNB avec rectificatif), États-Unis (SEC EDGAR : CIK, période, date, unité,
périmètre consolidé). Aucun de ces registres n'est interrogé par le logiciel tant que le cabinet n'a pas décidé (lot CJ6) : la personne
relit le registre officiel et recopie la fiche (« relevé manuel »), le numéro est contrôlé (clé de contrôle) et l'adresse de la page doit
être celle du registre officiel du pays. La fiche du dossier et le registre sont affichés côte à côte ; seuls les champs cochés sont
reportés (``fiche5698.modifier_partie``, version attendue) ; la copie du relevé, sa date et l'auteur de la décision sont conservés
(``registres_decisions56122``). Deux homonymes dans des cantons (ou États) différents imposent un choix ; un champ non relevé reste « non
relevé » : jamais un zéro, jamais un défaut de pouvoir.

**A3 — « Contrôler le prix »** (``controler_prix``) : convention de prix d'une cession (valeur d'entreprise, dette brute, trésorerie, BFR
constaté, BFR cible), chaque montant avec sa devise, sa date, la version de la clause et sa page ou cellule. Le calcul est celui de
``routage56122.price`` (exemple contractuel uniquement) ; une cible absente donne « Prix à compléter » ; un ajout de trésorerie déjà
déduite de la dette est signalé par une question. Le calcul reste « indicatif » : il ne remplace pas la lecture de la clause.

Routes ``/api440/m56122/controles/<dossier>/date|prix|registre/releve|registre/appliquer`` (POST, CSRF, trois rôles ; dossier et droits
relus par ``parties56117``). Données fictives dans les essais.
"""
from datetime import date, datetime, timezone
from decimal import Decimal
from difflib import SequenceMatcher
from html import escape as e
import hashlib
import json
import re
import sqlite3
import uuid
from urllib.parse import urlparse

from .common import Stop, fold

EXPORT = (('dossiers', 'decisions_registres_etrangers', 'registres_decisions56122', 'desk.sqlite3', 'dossier'),)   # copie du relevé, date, auteur
MESSAGES = {
    'reference_absente': 'Indiquez la référence du texte (par exemple « CPC 145 » ou « article 145 du code de procédure civile »).',
    'date_invalide': 'Indiquez les deux dates au format AAAA-MM-JJ.',
    'montant_invalide': 'Montant illisible : chiffres seulement, avec au plus deux décimales.',
    'identifiant_invalide': 'Numéro refusé : vérifiez le format et la clé de contrôle.',
    'pays_non_couvert': 'Pays non couvert par ce relevé (Suisse, Belgique ou États-Unis).',
    'source_non_officielle': 'L’adresse de la page doit être celle du registre officiel de ce pays.',
    'releve_vide': 'Recopiez au moins la dénomination lue sur le registre.',
    'homonyme_a_choisir': 'Plusieurs entités portent ce nom dans des cantons ou États différents : choisissez celle du dossier.',
    'aucun_champ_retenu': 'Cochez au moins un champ à reporter.',
    'route_inconnue': 'Action introuvable.',
}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha(texte):
    return hashlib.sha256(str(texte).encode('utf-8')).hexdigest()


def _jour(valeur):
    try:
        return date.fromisoformat(str(valeur or '').strip()[:10])
    except ValueError:
        return None


# ======================================================================================== A1 — textes à la date du contrat
_CODES = {'cpc': 'CPC', 'code de procedure civile': 'CPC', 'c pr civ': 'CPC', 'cciv': 'C. civ.', 'code civil': 'C. civ.', 'c civ': 'C. civ.',
          'ccom': 'C. com.', 'code de commerce': 'C. com.', 'c com': 'C. com.', 'ctrav': 'C. trav.', 'code du travail': 'C. trav.', 'c trav': 'C. trav.'}


def reference(texte):
    """« article 145 du code de procédure civile », « CPC 145 », « art. 145 CPC » → « CPC 145 » ; autre texte : forme nettoyée."""
    t = re.sub(r'[^a-z0-9]+', ' ', fold(str(texte or ''))).strip()
    if not t:
        return ''
    code = ''
    for k in sorted(_CODES, key=len, reverse=True):
        if re.search(r'(?<![a-z])%s(?![a-z])' % re.escape(k), t):
            code = _CODES[k]
            t = re.sub(r'(?<![a-z])%s(?![a-z])' % re.escape(k), ' ', t)
            break
    m = re.search(r'(?:article |art )?([lrd]? ?\d+(?: \d+)*)', t)
    numero = re.sub(r'\s+', '-', m.group(1).strip()).upper().replace('L-', 'L. ').replace('R-', 'R. ').replace('D-', 'D. ') if m else ''
    if code and numero:
        return '%s %s' % (code, numero)
    return re.sub(r'\s+', ' ', str(texte or '')).strip()[:180]


def _resolveur_procedure(desk, ref):
    """Textes de procédure relevés pour la recette du référé-expertise (``textes_dates56122``)."""
    from . import textes_dates56122 as T
    m = re.fullmatch(r'CPC (\d+)', ref)
    if not m:
        return []
    return [{'identifiant': legiarti, 'source': T.LEGIFRANCE % (legiarti, debut), 'base': 'Légifrance (table relevée)', 'debut': debut,
             'fin': fin or None, 'consulte_le': T.RELEVE, 'passage': contenu} for art, debut, fin, legiarti, contenu in T.TEXTES if art == m.group(1)]


def _resolveur_index(desk, ref):
    """Index des textes validés par le cabinet (réglage ``textes_valides56122``, format de ``mcp_sources56122``) ; une ligne altérée
    (empreinte fausse, période invalide, adresse non sécurisée, relecteur absent) est écartée."""
    lignes = desk.settings('textes_valides56122', []) or []
    out = []
    for r in lignes if isinstance(lignes, list) else []:
        try:
            if reference(r['id']) != ref or not str(r.get('reviewed_by') or '').strip():
                continue
            u = urlparse(str(r['url']))
            debut, fin = _jour(r['from']), _jour(r['until']) if r.get('until') else None
            if u.scheme != 'https' or not u.hostname or debut is None or (fin is not None and fin <= debut):
                continue
            if hashlib.sha256(str(r['text']).encode()).hexdigest() != r['sha256']:
                continue
            out.append({'identifiant': str(r.get('version') or r['sha256'][:16]), 'source': str(r['url']), 'base': u.hostname, 'debut': debut.isoformat(),
                        'fin': fin.isoformat() if fin else None, 'consulte_le': str(r.get('consulted') or r.get('reviewed_on') or '')[:10],
                        'passage': str(r['text'])})
        except (KeyError, TypeError, ValueError):
            continue
    return out


RESOLVEURS_TEXTES = [_resolveur_procedure, _resolveur_index]


def _hote(url):
    return (urlparse(str(url or '')).hostname or '').lower()


def _a_la_date(versions, jour):
    """État de la résolution d'UNE date : ``('trouvee', v, preuves)``, ``('lacune', None, 0)``, ``('chevauchement', [...], n)``,
    ``('sans_borne', v, n)``."""
    hits = []
    for v in versions:
        if not v.get('debut'):
            hits.append(v)          # version « actuelle » sans borne de début : servie pour toute date
            continue
        d, f = _jour(v['debut']), _jour(v['fin']) if v.get('fin') else None
        if d and d <= jour and (f is None or jour < f):
            hits.append(v)
    if not hits:
        return 'lacune', None, 0
    par_id = {}
    for v in hits:
        par_id.setdefault(v['identifiant'], []).append(v)
    if len(par_id) > 1:
        return 'chevauchement', [x[0] for x in par_id.values()], len(par_id)
    groupe = next(iter(par_id.values()))
    preuves = len({_hote(v['source']) for v in groupe})   # deux reprises de la même base ne font qu'une preuve
    v = groupe[0]
    if not v.get('debut'):
        return 'sans_borne', v, preuves
    return 'trouvee', v, preuves


def _segments(texte):
    return [s.strip() for s in re.split(r'\s*;\s*|(?<=\.)\s+', str(texte or '')) if s.strip()]


def differences(avant, apres):
    """Passages retirés (« − ») et ajoutés (« + »), segment par segment."""
    a, b = _segments(avant), _segments(apres)
    out = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op in ('replace', 'delete'):
            out += [('−', x) for x in a[i1:i2]]
        if op in ('replace', 'insert'):
            out += [('+', x) for x in b[j1:j2]]
    return out


def versions_a_date(desk, texte_reference, date_contrat, date_comparaison):
    """Compare un texte à deux dates. Rend la conclusion (« identiques », « différentes », « suspendue ») avec chaque version et ses bornes."""
    ref = reference(texte_reference)
    if not ref:
        raise Stop('reference_absente')
    jours = [_jour(date_contrat), _jour(date_comparaison)]
    if None in jours:
        raise Stop('date_invalide')
    versions = []
    for resoudre in RESOLVEURS_TEXTES:
        versions += resoudre(desk, ref)
    consultation = _now()
    lignes, motifs = [], []
    for jour in jours:
        etat, v, preuves = _a_la_date(versions, jour)
        ligne = {'date': jour.isoformat(), 'etat': etat, 'preuves_independantes': preuves, 'version': None, 'versions': []}
        if etat in ('trouvee', 'sans_borne'):
            ligne['version'] = {'identifiant': v['identifiant'], 'source': v['source'], 'base': v['base'], 'debut': v['debut'] or None,
                                'fin_exclue': v['fin'], 'consulte_le': v['consulte_le'], 'lu_le': consultation, 'passage': v['passage'],
                                'empreinte': _sha(v['passage'])}
        if etat == 'lacune':
            motifs.append('Aucune version connue au %s : lacune, conclusion suspendue.' % jour.isoformat())
        elif etat == 'chevauchement':
            ligne['versions'] = [x['identifiant'] for x in v]
            motifs.append('Plusieurs versions se chevauchent au %s : conclusion suspendue.' % jour.isoformat())
        elif etat == 'sans_borne':
            motifs.append('Version « actuelle » servie sans date de début au %s : impossible de savoir si elle s’appliquait déjà, conclusion suspendue.' % jour.isoformat())
        lignes.append(ligne)
    out = {'reference': ref, 'dates': [j.isoformat() for j in jours], 'resolutions': lignes, 'consultation': consultation, 'motifs': motifs,
           'differences': [], 'question_transitoire': '', 'controle': 'Contrôler l’entrée en vigueur et les dispositions transitoires sur la source officielle (Légifrance pour le droit français).'}
    if not versions:
        out['conclusion'] = 'suspendue'
        out['motifs'] = ['Aucune source locale ne connaît « %s » : vérification manuelle sur la source officielle.' % ref]
        return out
    if motifs:
        out['conclusion'] = 'suspendue'
        return out
    v1, v2 = lignes[0]['version'], lignes[1]['version']
    if v1['identifiant'] == v2['identifiant']:
        out['conclusion'] = 'identiques'
        return out
    out['conclusion'] = 'différentes'
    out['differences'] = differences(v1['passage'], v2['passage'])
    tot, tard = sorted([lignes[0], lignes[1]], key=lambda x: x['date'])
    out['question_transitoire'] = (
        'Question transitoire à trancher par l’avocat : la version en vigueur à compter du %s (%s) s’applique-t-elle à la situation née '
        'sous la version précédente (%s, au %s) ? Relire les dispositions transitoires du texte modificatif ; rien n’est conclu ici.') % (
        tard['version']['debut'], tard['version']['identifiant'], tot['version']['identifiant'], tot['date'])
    return out


# ======================================================================================== A3 — contrôle du prix
POSTES_PRIX = (('valeur_entreprise', 'Valeur d’entreprise (prix de base)'), ('dette_brute', 'Dette financière brute'),
               ('tresorerie', 'Trésorerie'), ('bfr_constate', 'BFR constaté'), ('bfr_cible', 'BFR cible'))
PROVENANCE = (('devise', 'devise'), ('date', 'date'), ('clause', 'version de la clause'), ('emplacement', 'page ou cellule'))


def _euros(d):
    s = '{:,.2f}'.format(Decimal(d)).replace(',', ' ').replace('.', ',')
    return s[:-3] if s.endswith(',00') else s


def controler_prix(saisies, mode='net', ajout_tresorerie=False):
    """``saisies`` : ``{poste: {'montant', 'devise', 'date', 'clause', 'emplacement'}}`` (postes de ``POSTES_PRIX``). Rend le contrôle
    (statut, lignes, questions, provenance manquante) ; aucun montant n'est supposé."""
    from .routage56122 import price
    saisies = saisies if isinstance(saisies, dict) else {}
    montants, manquants, provenance, devises = {}, [], [], set()
    for cle, libelle in POSTES_PRIX:
        x = saisies.get(cle) if isinstance(saisies.get(cle), dict) else {}
        brut = re.sub(r'[\s  €]', '', str(x.get('montant') or '')).replace(',', '.')
        if not brut:
            manquants.append(libelle)
            montants[cle] = None
            continue
        if not re.fullmatch(r'-?\d{1,15}(?:\.\d{1,2})?', brut):
            raise Stop('montant_invalide')
        montants[cle] = brut
        absentes = [lib for k, lib in PROVENANCE if not str(x.get(k) or '').strip()]
        if absentes:
            provenance.append('%s : %s à renseigner' % (libelle, ', '.join(absentes)))
        if str(x.get('devise') or '').strip():
            devises.add(str(x['devise']).strip().upper())
    out = {'statut': '', 'lignes': [], 'questions': [], 'provenance_a_completer': provenance, 'manquants': manquants,
           'avertissement': 'Calcul indicatif selon la convention saisie : il ne remplace pas la lecture de la clause de prix et de ses annexes.'}
    if len(devises) > 1:
        out['statut'] = 'Devises différentes : conversion à décider'
        out['questions'].append('Les montants sont exprimés en %s : quelle devise et quel taux la clause retient-elle ?' % ', '.join(sorted(devises)))
        return out
    r = price(*(montants[k] for k, _l in POSTES_PRIX), mode='gross' if mode == 'gross' else 'net', extra_cash=bool(ajout_tresorerie))
    if r['status'] == 'Prix à compléter':
        out['statut'] = 'Prix à compléter'
        return out
    devise = next(iter(devises), '')
    unite = (' ' + ('€' if devise in ('EUR', '€') else devise)) if devise else ''
    out['statut'] = 'Calcul indicatif' + (' — provenance à compléter' if provenance else '')
    out['lignes'] = [('Dette nette', '%s − %s' % (_euros(montants['dette_brute']), _euros(montants['tresorerie'])), _euros(r['net']) + unite),
                     ('Écart de BFR', '%s − %s' % (_euros(montants['bfr_constate']), _euros(montants['bfr_cible'])), _euros(r['delta']) + unite),
                     ('Prix selon la convention', '%s − %s %s %s' % (_euros(montants['valeur_entreprise']), _euros(r['net']), '−' if Decimal(r['delta']) < 0 else '+',
                                                                      _euros(abs(Decimal(r['delta'])))), _euros(r['expected']) + unite)]
    out['resultats'] = {k: r[k] for k in ('net', 'delta', 'expected', 'other', 'gap', 'double')}
    if ajout_tresorerie:
        out['lignes'].append(('Variante avec ajout de trésorerie', 'ajout de %s' % _euros(montants['tresorerie']), _euros(r['other']) + unite))
        out['lignes'].append(('Écart entre les deux lectures', '', _euros(r['gap']) + unite))
        if r['double']:
            out['questions'].append('La trésorerie de %s est déjà déduite de la dette nette : l’ajout prévu correspond-il à une autre somme ?' % (
                _euros(montants['tresorerie']) + unite))
    return out


# ======================================================================================== A2 — registres étrangers (relevé manuel)
SCHEMA = '''
CREATE TABLE IF NOT EXISTS registres_decisions56122(id TEXT PRIMARY KEY, dossier TEXT NOT NULL, partie TEXT NOT NULL, pays TEXT NOT NULL,
  numero TEXT NOT NULL, releve_json TEXT NOT NULL, empreinte TEXT NOT NULL, source TEXT NOT NULL, lu_le TEXT NOT NULL, champs TEXT NOT NULL,
  auteur TEXT NOT NULL, decide_le TEXT NOT NULL, cle TEXT NOT NULL UNIQUE);
'''


def schema(desk):
    desk.db.executescript(SCHEMA)


def releve_registre(desk, acteur, dossier, data):
    """Relevé manuel d'un registre étranger pour une partie du dossier, comparé à la fiche : ``{'releve', 'comparaison', 'choix'}``.
    Rien n'est écrit sur la partie."""
    from . import parties56117 as P
    from . import registres_etrangers56119 as RE
    _, parties = P._parties(desk, acteur, dossier)
    pid = str(data.get('partie') or '')
    partie = next((p for p in parties if p['id'] == pid), None)
    if partie is None:
        raise Stop('introuvable')
    candidats = data.get('candidats') if isinstance(data.get('candidats'), list) else []
    choix = RE.homonymes(candidats) if candidats else {'choix_requis': False, 'groupes': []}
    if choix['choix_requis'] and not str(data.get('numero') or '').strip():
        raise Stop('homonyme_a_choisir')
    releve = RE.releve(str(data.get('pays') or ''), data.get('numero'), data.get('champs') or {}, str(data.get('url') or ''), str(data.get('lu_le') or ''))
    return {'releve': releve, 'comparaison': RE.comparer(partie, releve), 'choix': choix, 'partie': {'id': partie['id'], 'version': partie.get('version')},
            'message': 'Relevé contrôlé. Cochez les champs à reporter sur la fiche de la partie.'}


def appliquer_registre(desk, acteur, dossier, data):
    """Reporte les seuls champs cochés du relevé (version de la partie attendue) et garde la copie, la date et l'auteur de la décision."""
    from . import fiche5698 as F
    from . import parties56117 as P
    from . import registres_etrangers56119 as RE
    did, parties = P._parties(desk, acteur, dossier)
    pid = str(data.get('partie') or '')
    if not any(p['id'] == pid for p in parties):
        raise Stop('introuvable')
    releve = RE.releve(str(data.get('pays') or ''), data.get('numero'), data.get('champs') or {}, str(data.get('url') or ''), str(data.get('lu_le') or ''))
    retenus = [c for c in (data.get('retenus') or []) if c in RE.CHAMPS_REPORTABLES and str(releve['champs'].get(c) or '').strip()]
    if not retenus:
        raise Stop('aucun_champ_retenu')
    cle = str(data.get('cle') or '')
    if not cle:
        raise Stop('cle_idempotence_absente')
    schema(desk)
    deja = desk.db.execute('SELECT id, champs FROM registres_decisions56122 WHERE cle=?', (cle,)).fetchone()
    if deja:
        return {'decision': deja[0], 'champs': deja[1].split(','), 'message': 'Décision déjà enregistrée.'}
    row = F._partie(desk, did, pid)
    recu = F.modifier_partie(desk, acteur, did, pid, data.get('version'), P._formulaire_partie(row, **{c: releve['champs'][c] for c in retenus}), cle)
    ident = uuid.uuid4().hex
    copie = json.dumps(releve, ensure_ascii=False, sort_keys=True)
    try:
        desk.db.execute('INSERT INTO registres_decisions56122(id,dossier,partie,pays,numero,releve_json,empreinte,source,lu_le,champs,auteur,decide_le,cle) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (ident, str(did), pid, releve['pays'], releve['numero'], copie, _sha(copie), releve['source'], releve['lu_le'], ','.join(retenus),
                         str(acteur[0] if isinstance(acteur, (tuple, list)) else acteur)[:200], _now(), cle))
        desk.db.commit()
    except sqlite3.IntegrityError:
        pass
    desk.audit('registres56122_decision', {'dossier': str(did), 'pays': releve['pays'], 'champs': retenus})
    return {**(recu if isinstance(recu, dict) else {}), 'decision': ident, 'champs': retenus,
            'message': 'Partie mise à jour (%s) d’après le relevé de %s du %s.' % (', '.join(RE.CHAMPS_REPORTABLES[c] for c in retenus), releve['source'], releve['lu_le'][:10])}


def decisions(desk, dossier):
    schema(desk)
    return [dict(zip(('id', 'partie', 'pays', 'numero', 'source', 'lu_le', 'champs', 'auteur', 'decide_le'), r)) for r in desk.db.execute(
        'SELECT id, partie, pays, numero, source, lu_le, champs, auteur, decide_le FROM registres_decisions56122 WHERE dossier=? ORDER BY decide_le', (str(dossier),))]


# ======================================================================================== routes /api440/m56122/controles/<dossier>/…
def allowed(role, method, api):
    return str(api or '').startswith('m56122/controles/') and method == 'POST' and role in ('administrateur', 'avocat', 'assistant')


STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'version_perimee': '409 Conflict', 'homonyme_a_choisir': '409 Conflict'}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        parts = [x for x in name[len('m56122/controles/'):].split('?', 1)[0].strip('/').split('/') if x]
        if len(parts) < 2:
            raise Stop('route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        dossier, action = parts[0], '/'.join(parts[1:])
        from . import parties56117 as P
        if action == 'date':
            P._parties(desk, acteur, dossier)
            r = versions_a_date(desk, data.get('reference'), data.get('date_contrat'), data.get('date_comparaison'))
            return out({**r, 'html': html_versions(r)})
        if action == 'prix':
            P._parties(desk, acteur, dossier)
            r = controler_prix(data.get('saisies') or {}, str(data.get('mode') or 'net'), bool(data.get('ajout_tresorerie')))
            return out({**r, 'html': html_prix(r)})
        if action == 'registre/releve':
            r = releve_registre(desk, acteur, dossier, data)
            return out({**r, 'html': html_comparaison(r)})
        if action == 'registre/appliquer':
            return out(appliquer_registre(desk, acteur, dossier, data))
        raise Stop('route_inconnue')
    except Stop as ex:
        code = str(ex).split(':')[0]
        from .erreurs5634 import explain
        from .registres_etrangers56119 import MESSAGES_RELEVE
        message = MESSAGES.get(code) or MESSAGES_RELEVE.get(code) or explain(code)
        return out({'error': code, 'message': message}, STATUTS.get(code, '422 Unprocessable Entity'))


# ======================================================================================== rendu (fragments affichés par v56122-controles.js)
def html_versions(r):
    lignes = []
    for x in r['resolutions']:
        v = x['version']
        if v:
            lignes.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></td><td class="v122-empreinte">%s</td></tr>' % (
                e(x['date']), e(v['identifiant']), e(v['debut'] or 'sans borne'), e(v['fin_exclue'] or 'en vigueur'), e(v['source'], quote=True), e(v['base']), e(v['empreinte'][:12])))
        else:
            lignes.append('<tr><td>%s</td><td colspan="5">%s</td></tr>' % (e(x['date']), e({'lacune': 'Aucune version connue', 'chevauchement': 'Versions qui se chevauchent : ' + ', '.join(x['versions'])}.get(x['etat'], x['etat']))))
    diff = ''.join('<li class="v122-diff-%s">%s %s</li>' % ('moins' if s == '−' else 'plus', e(s), e(t)) for s, t in r['differences'])
    return ('<div class="v122-resultat" data-conclusion="%s"><p><strong>%s</strong> — %s</p>'
            '<table class="v122-table"><thead><tr><th>Date</th><th>Version</th><th>Début</th><th>Fin (exclue)</th><th>Source</th><th>Empreinte</th></tr></thead><tbody>%s</tbody></table>'
            '%s%s%s<p class="ax-muted">%s</p></div>') % (
        e(r['conclusion'], quote=True), e(r['reference']), e({'identiques': 'Même version aux deux dates', 'différentes': 'Versions différentes', 'suspendue': 'Conclusion suspendue'}[r['conclusion']]),
        ''.join(lignes), ('<ul class="v122-diff">%s</ul>' % diff) if diff else '', ''.join('<p class="v122-motif">%s</p>' % e(m) for m in r['motifs']),
        ('<p class="v122-transitoire">%s</p>' % e(r['question_transitoire'])) if r['question_transitoire'] else '', e(r['controle']))


def html_prix(r):
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (e(a), e(b), e(c)) for a, b, c in r['lignes'])
    extra = ''.join('<p class="v122-question">%s</p>' % e(q) for q in r['questions'])
    extra += ''.join('<p class="v122-motif">%s</p>' % e(p) for p in r['provenance_a_completer'])
    if r['manquants']:
        extra += '<p class="v122-motif">À compléter : %s.</p>' % e(', '.join(r['manquants']))
    return '<div class="v122-resultat"><p><strong>%s</strong></p>%s%s<p class="ax-muted">%s</p></div>' % (
        e(r['statut']), ('<table class="v122-table"><tbody>%s</tbody></table>' % corps) if corps else '', extra, e(r['avertissement']))


def html_comparaison(r):
    from .registres_etrangers56119 import CHAMPS_REPORTABLES
    lignes = []
    for x in r['comparaison']:
        coche = ('<input type="checkbox" name="retenus" value="%s"%s aria-label="Reporter %s">' % (
            e(x['champ'], quote=True), ' checked' if x['different'] else '', e(x['libelle'], quote=True))) if x['champ'] in CHAMPS_REPORTABLES and x['registre'] else ''
        lignes.append('<tr%s><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            ' class="v122-ecart"' if x['different'] else '', e(x['libelle']), e(x['fiche'] or '—'), e(x['registre'] or 'non relevé'), coche))
    rel = r['releve']
    return ('<div class="v122-resultat"><p><strong>%s</strong> — %s n° %s, relevé du %s</p>'
            '<table class="v122-table"><thead><tr><th>Champ</th><th>Fiche du dossier</th><th>Registre</th><th>Reporter</th></tr></thead><tbody>%s</tbody></table>'
            '%s<button type="button" class="ax-btn" data-v122-appliquer>Reporter les champs cochés</button></div>') % (
        e(rel['source']), e(rel['identifiant_libelle']), e(rel['numero']), e(rel['lu_le'][:10]), ''.join(lignes),
        ''.join('<p class="v122-motif">%s</p>' % e(a) for a in rel['avertissements']))


def _champ(nom, libelle, type_='text', aide='', **attrs):
    plus = ''.join(' %s="%s"' % (k.replace('_', '-'), e(str(v), quote=True)) for k, v in attrs.items())
    return '<label class="v122-champ"><span>%s</span><input type="%s" name="%s"%s>%s</label>' % (
        e(libelle), type_, e(nom, quote=True), plus, ('<small>%s</small>' % e(aide)) if aide else '')


def panneau_html(prefix, dossier, parties=()):
    """Synthèse du dossier : « Vérifier à la date du contrat », « Contrôler le prix » et le relevé d'un registre étranger."""
    d = e(str(dossier), quote=True)
    postes = ''.join('<fieldset class="v122-poste" data-poste="%s"><legend>%s</legend>%s%s%s%s%s</fieldset>' % (
        e(cle, quote=True), e(lib), _champ('montant', 'Montant', inputmode='decimal'), _champ('devise', 'Devise', value='EUR', size='4'),
        _champ('date', 'Date', 'date'), _champ('clause', 'Version de la clause'), _champ('emplacement', 'Page ou cellule')) for cle, lib in POSTES_PRIX)
    options = ''.join('<option value="%s">%s</option>' % (e(str(p.get('id') or ''), quote=True), e(str(p.get('nom') or ''))) for p in parties)
    from .registres_etrangers56119 import IDENTIFIANTS
    pays = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v['pays'])) for k, v in IDENTIFIANTS.items())
    return ('<details class="v122-controles" data-v122-controles="%s"><summary>Contrôles du dossier (sans IA)</summary>'
            '<form class="v122-form" data-v122-route="date"><h4>Vérifier à la date du contrat</h4>%s%s%s'
            '<button type="submit" class="ax-btn">Vérifier à la date du contrat</button><div class="v122-sortie" aria-live="polite"></div></form>'
            '<form class="v122-form" data-v122-route="prix"><h4>Contrôler le prix</h4><p class="ax-muted">Chaque montant avec sa devise, sa date, la version '
            'de la clause et sa page ou cellule.</p>%s<label class="v122-champ"><input type="checkbox" name="ajout_tresorerie"> <span>La clause ajoute la trésorerie au prix</span></label>'
            '<label class="v122-champ"><span>Dette retenue</span><select name="mode"><option value="net">Dette nette</option><option value="gross">Dette brute</option></select></label>'
            '<button type="submit" class="ax-btn">Contrôler le prix</button><div class="v122-sortie" aria-live="polite"></div></form>'
            '<form class="v122-form" data-v122-route="registre/releve"><h4>Registre étranger (relevé manuel)</h4><p class="ax-muted">Ouvrez le registre officiel, '
            'recopiez la fiche : rien n’est interrogé par le logiciel.</p><label class="v122-champ"><span>Partie</span><select name="partie">%s</select></label>'
            '<label class="v122-champ"><span>Pays</span><select name="pays">%s</select></label>%s%s%s%s%s%s%s'
            '<button type="submit" class="ax-btn">Comparer à la fiche</button><div class="v122-sortie" aria-live="polite"></div></form>'
            '</details>%s') % (
        d, _champ('reference', 'Référence du texte', placeholder='CPC 145', required='required'), _champ('date_contrat', 'Date du contrat', 'date', required='required'),
        _champ('date_comparaison', 'Date de comparaison', 'date', required='required'), postes, options, pays,
        _champ('numero', 'Numéro (IDE, BCE ou CIK)', required='required'), _champ('url', 'Adresse de la page du registre', 'url', required='required'),
        _champ('lu_le', 'Lu le', 'date', required='required'), _champ('nom', 'Dénomination'), _champ('adresse', 'Adresse'),
        _champ('canton', 'Canton ou État'), _champ('pouvoirs', 'Pouvoirs de signature ou publiés', aide='Laisser vide si non relevé : ce n’est pas un défaut de pouvoir.'),
        '<link rel="stylesheet" href="%s"><script defer src="%s"></script>' % (e(prefix + '/static/v56122-controles.css', quote=True), e(prefix + '/static/v56122-controles.js', quote=True)))

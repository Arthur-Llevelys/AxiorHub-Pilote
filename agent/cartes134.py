"""5.6.134 (lot pays et cartes) : sept cartes « Produire » (divorce, pension alimentaire, protection des majeurs, succession, exécution mobilière,
exécution immobilière, pénal) adaptées au droit du dossier.

Une seule source de cartes : le catalogue de ``produire56120``. La carte garde le même identifiant partout (``p134_<carte>``) ; à l'ouverture du
questionnaire, ``resoudre`` choisit la trame du droit du dossier (``p134_<carte>_<droit>``), livrée dans ``bibliotheque5639.BUILTIN`` et posée par
``questionnaires56108``. Une combinaison sans contenu fiable est refusée avec une explication : rien n'est inventé, et le droit français ne remplace
jamais un autre droit.

Le document est propre (``document='propre'``) : rubriques sans numéro d'article, aucune mention de bibliothèque, aucun point « à vérifier ». Les pièces à
réunir, les points à vérifier, les délais et les limites s'affichent à l'écran (``panneau_html``). Des crochets restés dans le texte sont signalés et empêchent
de dire le document prêt. Les délais viennent des modules existants ; quand il n'y en a pas, la carte le dit.
"""
from html import escape as e
import re

from .bibliotheque_droits56108 import PROCEDURE, _R, _q, _t
from .common import fold
from .cartes134_droits import DROITS, LANGUE, LIMITES, ORIENTATIONS, VERIFIE_LE
from .cartes134_textes import CADRE, CARTES, GROUPES, OUVERTURES, PLAN, RUBRIQUES, TEXTES

PREFIXE = 'p134_'
# Carte de cette table → identifiant de la carte dans le catalogue de Produire
CATALOGUE = {'divorce': 'divorce', 'pension': 'pension_alimentaire', 'protection': 'protection_majeurs', 'succession': 'succession',
             'mobilier': 'execution_mobiliere', 'immobilier': 'execution_immobiliere', 'penal': 'penal'}
LIBELLES = {'divorce': 'divorce', 'pension': 'pension alimentaire', 'protection': 'protection d’un majeur', 'succession': 'succession',
            'mobilier': 'exécution mobilière', 'immobilier': 'exécution immobilière', 'penal': 'affaire pénale'}
CROCHETS = re.compile(r'\[[^\[\]\n]{1,300}\]')
# Ce qui reste à compléter, dans les cinq langues ; « [sic] », « [...] » ou un mot ajouté dans une citation ne sont pas des oublis
_A_COMPLETER = re.compile(r'(?:a (?:completer|verifier|confirmer|preciser)|zu (?:erganzen|prufen)|a completar|por (?:completar|comprobar)|to be (?:completed|checked|confirmed)'
                          r'|taydennettava|tarkistettava|tbd|tbc|x{3,}|[●•■▪])\b|[●•■▪]')
_NOM_DE_CHAMP = re.compile(r'[^\W\d_][^\W_]*(?:[ _’\'-][^\W_]+)*')
MESSAGE_ABSENT = 'Cette carte n’a pas encore de contenu vérifié pour ce droit : %s. Vérifiez le droit du dossier, ou partez d’un modèle du cabinet.'
MESSAGE_PENAL_US = 'Le pénal américain a son propre atelier, dans l’onglet Procès.'


def ident(carte, droit=''):
    return PREFIXE + carte + ('_' + droit.lower().replace('-', '_') if droit else '')


GENERIQUES = {ident(c): c for c in CARTES}
VARIANTES = {ident(c, d): (c, d) for c, d in DROITS}


# ------------------------------------------------------------------------------------------------ trames et questionnaires
def _trame(carte, droit):
    langue = LANGUE[droit]
    d, cadre, x = DROITS[(carte, droit)], CADRE[langue], TEXTES[carte][langue]
    ouverture = OUVERTURES.get(carte)
    variables = [('juridiction', cadre['juridiction'], ''), ('client', cadre['client'], ''), ('qualite', x['qualite'], ''), ('adverse', x['adverse'], ''),
                 ('avocat', cadre['nom_avocat'], '')]
    texte = ['{{juridiction}}', '# ' + (cadre['titre'] % d['titre']).upper(), cadre['pour'] + ' : {{client}} — {{qualite}}',
             cadre['avocat'] + ' : {{avocat}}', x['role'] + ' : {{adverse}}']
    if langue != 'fr':   # l'espace avant les deux-points est française
        texte = [l.replace(' : ', ': ') for l in texte]
    for rubrique, cles in PLAN[carte]:
        lignes = ['{{%s}}' % k for k in cles]
        variables += [(k, d['question'] if k == 'precision' else x[k], '') for k in cles]
        if ouverture and ouverture[1] in cles:
            i = cles.index(ouverture[1])
            if len(cles) == 1:
                texte += ['[[si %s]]' % ouverture[0], '## ' + RUBRIQUES[langue][rubrique], lignes[0], '[[fin]]']
                continue
            lignes[i:i + 1] = ['[[si %s]]' % ouverture[0], lignes[i], '[[fin]]']
        texte += ['## ' + RUBRIQUES[langue][rubrique]] + lignes
    texte += ['## ' + cadre['regles'], d['regle'], '## ' + cadre['demandes'], '{{demandes}}', '## ' + cadre['pieces'], '{{pieces}}', cadre['fait'], '{{avocat}}']
    variables += [('demandes', cadre['demandes_q'], ''), ('pieces', cadre['pieces_q'], ''), ('lieu', cadre['lieu'], ''), ('date_acte', cadre['date_acte'], '')]
    clauses = [(ouverture[0], x[ouverture[0]], False)] if ouverture else []
    titre = cadre['titre'] % d['titre']
    t = _t(ident(carte, droit), droit, langue, PROCEDURE, 'autre', titre,
           _R('Exposé des faits et des demandes : %s.' % LIBELLES[carte], 'Statement of facts and orders sought: ' + titre, 'Sachverhalt und Anträge: ' + titre,
              'Hechos y peticiones: ' + titre), (), variables, clauses, texte,
           [d['regle']] + ['%s — consulté le %s' % (u, VERIFIE_LE) for u in d['sources']])
    t.update(territoire=droit, matiere=LIBELLES[carte], version_trame=1, redaction_le=VERIFIE_LE, relecteur='', trame_structure=True, document='propre',
             portee='%s — trame de STRUCTURE à l’état de brouillon, à relire par un avocat compétent dans ce droit' % droit)
    return t


def _question(carte, droit):
    langue = LANGUE[droit]
    ouverture = OUVERTURES.get(carte)
    propres = [k for _, cles in PLAN[carte] for k in cles]
    groupes = {**{k: GROUPES[k] for k in propres}, 'demandes': 'litiges', 'pieces': 'conditions', 'lieu': 'conditions', 'date_acte': 'conditions',
               'qualite': 'parties', 'juridiction': 'parties', 'avocat': 'parties'}
    precisions = {k: {'type': 'texte', 'multiligne': True, 'longueur_max': 4000} for k in propres + ['demandes', 'pieces']}
    precisions['qualite'] = {'type': 'texte'}
    precisions['juridiction'] = {'type': 'texte'}
    if ouverture:
        precisions[ouverture[1]]['actif_si'] = {'champ': ouverture[0], 'egal': True}
    q = _q(groupes, {k: CADRE[langue]['aide'] for k in propres + ['demandes']}, (), parties=('client', 'adverse'), precisions=precisions)
    q['questions_directes'] = {ouverture[0]: 'operation'} if ouverture else {}   # une vraie question, posée avant celle qu'elle ouvre
    q['confirmer'] = ['client', 'adverse', 'avocat', 'juridiction', 'demandes']
    return q


TEMPLATES = [_trame(c, d) for c, d in DROITS]
QUESTIONS = {ident(c, d): _question(c, d) for c, d in DROITS}
CORRESPONDANCE = {**{g: CATALOGUE[c] for g, c in GENERIQUES.items()}, **{v: CATALOGUE[c] for v, (c, _) in VARIANTES.items()}}


# ------------------------------------------------------------------------------------------------ droit du dossier → trame
def droit_du_dossier(desk, dossier):
    from .juridiction56120 import droit
    return droit(desk, dossier)


def absence(carte, droit):
    """Phrase d'explication quand la carte n'a pas de contenu fiable dans ce droit, sinon ``''``."""
    if (carte, droit) in DROITS:
        return ''
    if (carte, droit) in ORIENTATIONS:
        return ORIENTATIONS[(carte, droit)]
    if carte == 'penal' and droit.startswith('US'):
        return MESSAGE_PENAL_US
    from .juridiction56120 import libelle_affiche
    return MESSAGE_ABSENT % libelle_affiche(droit)


def resoudre(desk, modele, dossier):
    """Trame à ouvrir : l'identifiant général d'une carte devient la trame du droit du dossier ; tout autre modèle est rendu tel quel (une variante
    choisie exprès dans la bibliothèque reste celle que l'avocat a choisie)."""
    carte = GENERIQUES.get(str(modele or ''))
    if not carte:
        return modele
    droit = droit_du_dossier(desk, dossier)
    raison = absence(carte, droit)
    if raison:
        from .erreurs5634 import Qualified
        raise Qualified('carte_sans_contenu', precision=raison)
    return ident(carte, droit)


# ------------------------------------------------------------------------------------------------ délais : modules existants, jamais recopiés
UNITES = {'jours': 'jours', 'jours_habiles': 'jours ouvrables', 'semaines': 'semaines', 'mois': 'mois', 'annees': 'ans', 'ans': 'ans', 'jour': 'jours'}


def _nombre(x):
    return x if isinstance(x, int) else None


def delais(carte, droit, desk=None):
    """Délais de la carte lus dans les modules existants : ``[{'libelle', 'duree', 'texte', 'depart'}]``. Une règle retirée ou illisible disparaît,
    elle n'est jamais remplacée par une valeur écrite ici. ``desk`` : la correction du cabinet l'emporte (``delais132.en_vigueur``)."""
    from pathlib import Path
    import json
    out, cache = [], {}

    def lire(nom):
        if nom not in cache:
            try:
                cache[nom] = json.loads((Path(__file__).parent / 'data' / nom).read_text(encoding='utf-8'))
            except (OSError, ValueError):
                cache[nom] = {}
        return cache[nom]
    for cle in (DROITS.get((carte, droit)) or {}).get('delais', ()):
        source, _, regle = cle.partition(':')
        if not regle:
            from . import delais132 as D
            try:
                fiches = cache.setdefault('delais132', D.catalogue()[0])
                _, r, _, _ = D.en_vigueur(desk, cle, fiches)
            except Exception:   # noqa: BLE001 — règle absente ou refusée par son module : rien n'est affiché à sa place
                continue
            out.append({'libelle': r['acte'], 'nombre': _nombre(r['nombre']), 'unite': r['unite'], 'texte': r['texte'], 'depart': r['depart']})
            continue
        if source == 'QC':
            d = lire('regles_delais_caqc56120.json')
            r = next((x for x in d.get('regles') or [] if x.get('id') == regle), None)
            if r:
                out.append({'libelle': r['libelle'], 'nombre': r['duree']['nombre'], 'unite': r['duree']['unite'], 'texte': r['sources'][0]['reference'], 'depart': 'Protocole de l’instance'})
            continue
        d = lire({'CPC': 'deadline_rules450.json', 'LIM': 'limitation_rules500.json'}.get(source, ''))
        liste = d.get('rules') or [] if isinstance(d, dict) else d
        r = next((x for x in liste if x.get('id') == regle), None)
        if r:
            departs = (d.get('start_events') or {}).get(r.get('start_event'), '') if isinstance(d, dict) else ' ; '.join(x['label'] for x in r.get('start_events') or ())
            out.append({'libelle': r['label'], 'nombre': r['amount'], 'unite': r['unit'], 'texte': ', '.join(r['articles']), 'depart': departs})
    return out


# ------------------------------------------------------------------------------------------------ document propre et panneau à l'écran
def crochets(paras):
    """Passages entre crochets restés dans le document (texte, style) : à compléter ou à retirer avant l'envoi."""
    def reste(m):
        dedans = m[1:-1].strip()
        return bool(_A_COMPLETER.match(fold(dedans)) or (len(dedans) > 1 and dedans.isupper() and _NOM_DE_CHAMP.fullmatch(dedans)))
    return list(dict.fromkeys(m for p, _ in paras for m in CROCHETS.findall(str(p)) if reste(m)))


def controle_crochets(instantane, apercu):
    """Point de contrôle à l'écran, pour les documents propres seulement ; ``None`` s'il ne reste rien."""
    restes = crochets(apercu['paras']) if instantane.get('document') == 'propre' else []
    if not restes:
        return None
    return {'code': 'crochets', 'bloquant': True, 'message': 'Passages entre crochets à compléter dans le document : %s.' % ' ; '.join(x[:80] for x in restes[:6])}


def _liste(lignes, langue):
    return '<ul lang="%s">%s</ul>' % (langue, ''.join('<li>%s</li>' % e(x) for x in lignes))


def panneau_html(desk, modele):
    """Aide à l'écran d'une des sept cartes : pièces, points à vérifier, délais, sources, limites. Rien de tout cela n'entre dans le document."""
    if modele not in VARIANTES:
        return ''
    from .juridiction56120 import libelle_affiche
    carte, droit = VARIANTES[modele]
    langue, d = LANGUE[droit], DROITS[(carte, droit)]
    x = TEXTES[carte][langue]
    lignes = delais(carte, droit, desk)
    if lignes:
        bloc = '<ul>%s</ul>' % ''.join('<li><span>%s</span> : <strong>%s <span>%s</span></strong> · <span>%s</span>%s</li>' % (
            e(r['libelle']), e(str(r['nombre'] or '—')), e(UNITES.get(r['unite'], r['unite'])), e(r['texte']), (' · <span>%s</span>' % e(r['depart'])) if r['depart'] else '')
            for r in lignes)
        bloc += '<p>Date à calculer et à vérifier dans l’onglet Délais.</p>'
    else:
        bloc = '<p>Aucun délai enregistré dans AxiorHub pour cette carte et ce droit : à rechercher avant toute date.</p>'
    sources = ''.join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></li>' % (e(u, quote=True), e(u.split('/')[2])) for u in d['sources'])
    return ('<section class="ax-card p134-aide" aria-labelledby="p134-titre"><h3 id="p134-titre">Pour préparer ce document</h3>'
            '<p>Droit du document : <strong>%s</strong>. Ces notes restent à l’écran, elles ne sont jamais écrites dans le document.</p>'
            '<h4>Pièces à réunir</h4>%s<h4>À vérifier</h4>%s<h4>Délais</h4>%s%s<h4>Limites</h4><p lang="%s">%s</p></section>') % (
        e(libelle_affiche(droit)), _liste(x['pieces'], langue), _liste(d['verifier'] + x['verifier'], langue), bloc,
        ('<h4>Sources officielles</h4><ul>%s</ul>' % sources) if sources else '', langue, e(LIMITES[droit]))
